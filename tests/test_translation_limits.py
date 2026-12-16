"""Distinguish documented HTTP outcomes and preserve them across automatic fallback."""

from functools import partial
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate import transport


class ProviderStatusTests(TestCase):
    def setUp(self):
        self.client = tr.Translator()
        create = self.enterContext(patch.object(transport.requests, "Session"))
        self.response = create.return_value.get.return_value.__enter__.return_value
        self.response.status_code = 200
        self.response.text = "sensitive response"

    def request(self, engine):
        return self.client._request(engine, engine, "sample text", "auto", "zh-CN")

    def assert_failure(self, engine, reason):
        with self.assertRaises(tr.Unavailable) as exc:
            self.request(engine)
        self.assertEqual(str(exc.exception), reason)

    def test_http_statuses(self):
        for engine in (tr.GOOGLE, tr.MOZHI, tr.MEMORY):
            for status in (403, 429, 500, 502):
                with self.subTest(engine=engine, status=status):
                    self.response.status_code = status
                    self.assert_failure(engine, "服务限流" if status == 429 else "服务暂不可用")

    def test_wrapped_mozhi_rate_limit(self):
        self.response.status_code = 500
        for body in ("Status code: 429", '{"statusCode":429}', "upstream 429 Too Many Requests"):
            self.response.text = body + " sensitive response"
            self.assert_failure(tr.MOZHI, "服务限流")
        self.response.text = "request id 429"
        self.assert_failure(tr.MOZHI, "服务暂不可用")
        self.response.status_code = 200
        self.response.json.return_value = {"error": "status code: 429"}
        self.assert_failure(tr.MOZHI, "服务限流")
        self.response.json.return_value = {"statusCode": 429}
        self.assert_failure(tr.MOZHI, "服务限流")
        self.response.json.return_value = {"translated-text": "status code: 429"}
        self.assertEqual(self.request(tr.MOZHI), "status code: 429")

    def test_memory_http_429_respects_explicit_quota_and_plain_errors(self):
        self.response.status_code = 429
        self.response.json.return_value = {"quotaFinished": True}
        self.assert_failure(tr.MEMORY, "额度已用完")
        self.response.json.side_effect = ValueError("sensitive response")
        self.assert_failure(tr.MEMORY, "服务限流")

    def test_memory_internal_status_and_real_quota(self):
        for data, reason in (
            ({"responseStatus": 429}, "服务限流"),
            ({"responseStatus": "429", "quotaFinished": False}, "服务限流"),
            ({"responseStatus": 403}, "服务暂不可用"),
            ({"responseStatus": 500, "quotaFinished": "false"}, "服务暂不可用"),
            ({"responseStatus": 200, "quotaFinished": True}, "额度已用完"),
            ({"responseStatus": 429, "quotaFinished": "true"}, "额度已用完"),
        ):
            with self.subTest(data=data):
                self.response.json.return_value = dict(data, responseDetails="sensitive response")
                self.assert_failure(tr.MEMORY, reason)


class CombinedFailureTests(TestCase):
    def setUp(self):
        self.client = tr.Translator()
        self.enterContext(patch.object(tr, "early_fallback_enabled", return_value=False))

    def failed(self, message, engine=tr.AUTO):
        with self.assertRaises(tr.Unavailable) as exc:
            self.client.translate("Hello", "auto", "", engine)
        self.assertEqual(str(exc.exception), message)
        return exc.exception.retry_after

    def test_only_rate_limits_stay_rate_limits(self):
        self.client.cached = Mock(side_effect=tr.Unavailable("服务限流"))
        for _ in range(2):
            self.assertTrue(50 < self.failed("服务限流", tr.AUTO) <= 60)
        self.assertEqual(self.client.cached.call_count, 3)

    def test_quota_is_not_conflated_with_rate_limiting(self):
        self.client.cached = Mock(side_effect=tr.Unavailable("额度已用完"))
        self.assertTrue(50 < self.failed("额度已用完", tr.MEMORY) <= 60)
        self.failed("额度已用完", tr.MEMORY)
        self.client.cached.assert_called_once()

    def test_retries_report_both_causes_including_cooling_routes(self):
        self.client.cached = Mock(
            side_effect=[
                tr.Unavailable("服务限流"),
                tr.requests.Timeout("sensitive"),
                tr.Unavailable("服务限流"),
            ]
        )
        for _ in range(2):
            self.assertTrue(0 < self.failed("部分服务限流 · 连接超时") <= 6)
        self.assertEqual(self.client.cached.call_count, 3)

    def test_previously_blocked_service_is_reported_only_for_selected_engines(self):
        self.client._pause((tr.GOOGLE, tr._ROUTES[tr.GOOGLE][0]), "服务限流")
        self.client.cached = Mock(side_effect=tr.requests.Timeout())
        self.failed("部分服务限流 · 连接超时")
        self.failed("连接超时", tr.MOZHI)
        self.assertEqual(
            [c.args[0] for c in self.client.cached.call_args_list], [tr.MOZHI, tr.MEMORY]
        )

    def test_deadline_does_not_hide_early_rate_limit(self):
        release = Event()
        self.addCleanup(release.set)

        def fetch(name, *_):
            if name == tr.GOOGLE:
                raise tr.Unavailable("服务限流")
            release.wait(2)
            return "late reply"

        self.client.cached = Mock(side_effect=fetch)
        first = self.client._transport.first_success
        self.client._transport.first_success = partial(first, budget=0.1)
        self.assertTrue(0 < self.failed("部分服务限流 · 连接超时") <= 6)
        self.assertFalse(release.is_set())
        self.assertEqual(self.client.cached.call_count, 2)
