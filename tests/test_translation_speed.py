"""Deterministic translation failover checks. No live HTTP, HKCU writes or desktop capture."""

from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from crow_overlay_app.config import settings
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate import transport
from crow_overlay_app.ui.actions import OverlayActions


class RoutingTests(TestCase):
    def setUp(self):
        self.client = tr.Translator()
        self.early = self.enterContext(
            patch.object(tr, "early_fallback_enabled", return_value=True)
        )
        self.enterContext(patch.object(transport, "HEDGE_SECONDS", 0.025))

    def translate(self, text="Hello", engine=tr.AUTO):
        return self.client.translate(text, "auto", "", engine)

    def test_late_primary_cannot_overwrite_accepted_reply_or_start_more_segments(self):
        release, done = Event(), Event()
        self.addCleanup(release.set)

        def fetch(name, *_):
            if name == tr.GOOGLE:
                release.wait(2)
                done.set()
                return "旧"
            return "新"

        self.client.cached = Mock(side_effect=fetch)
        text = "a" * 1600
        self.assertEqual(self.translate(text), ("新新", tr.MOZHI))
        self.assertFalse(done.is_set())
        release.set()
        self.assertTrue(done.wait(1))
        self.assertEqual(self.translate(text), ("新新", tr.MOZHI))
        self.assertEqual(self.client.last[tr.AUTO][0], tr.MOZHI)
        self.assertEqual(
            [c.args[0] for c in self.client.cached.call_args_list], [tr.GOOGLE, tr.MOZHI, tr.MOZHI]
        )

    def test_first_valid_response_even_when_fast_service_returns_empty_text(self):
        other = Event()

        def fetch(name, *_):
            if name == tr.GOOGLE:
                other.wait(1)
                return "你好"
            other.set()
            return "   "

        self.client.cached = Mock(side_effect=fetch)
        self.assertEqual(self.translate(), ("你好", tr.GOOGLE))
        self.assertTrue(other.is_set())
        self.assertEqual(self.client.cached.call_count, 2)

    def test_no_parallel_requests_without_opt_in_or_outside_auto(self):
        self.early.return_value = False
        for engine in (tr.AUTO, tr.GOOGLE, tr.MOZHI, tr.MEMORY):
            with self.subTest(engine=engine):
                seen = Event()

                def fetch(name, *_):
                    if name != tr.GOOGLE:
                        seen.set()
                    else:
                        seen.wait(0.06)
                    return "成功"

                self.client.cached = Mock(side_effect=fetch)
                self.assertEqual(self.translate(engine=engine)[0], "成功")
                self.client.cached.assert_called_once()
                self.early.return_value = True
        self.early.assert_called_once()

    def test_memory_waits_even_if_first_provider_throttled(self):
        second = Event()

        def fetch(name, *_):
            if name == tr.GOOGLE:
                raise tr.Unavailable("服务限流")
            if name == tr.MOZHI:
                second.wait(0.08)
                raise tr.requests.Timeout()
            second.set()
            return "备用"

        self.client.cached = Mock(side_effect=fetch)
        self.assertEqual(self.translate(), ("备用", tr.MEMORY))
        self.assertEqual(
            [c.args[0] for c in self.client.cached.call_args_list], [tr.GOOGLE, tr.MOZHI, tr.MEMORY]
        )
        # Previous success with MyMemory never changes the fallback order.
        self.client.cooldown.clear()
        self.client.cached = Mock(return_value="主线")
        self.assertEqual(self.translate("Good day"), ("主线", tr.GOOGLE))

    def test_memory_never_overlaps_a_running_primary_when_one_is_cooling(self):
        self.client._pause((tr.GOOGLE, tr._ROUTES[tr.GOOGLE][0]), "服务限流")
        early = Event()

        def fetch(name, *_):
            if name == tr.MEMORY:
                early.set()
            early.wait(0.08)
            return "结果"

        self.client.cached = Mock(side_effect=fetch)
        self.assertEqual(self.translate(), ("结果", tr.MOZHI))
        self.assertFalse(early.is_set())

    def test_mixed_outage_retries_as_soon_as_any_provider_recovers(self):
        def fetch(name, *_):
            if name == tr.MEMORY:
                raise tr.Unavailable("服务限流")
            raise tr.requests.Timeout()

        self.client.cached = Mock(side_effect=fetch)
        for text in ("Hello", "New sentence"):
            with self.assertRaisesRegex(tr.Unavailable, "连接超时") as exc:
                self.translate(text)
            self.assertTrue(0 < exc.exception.retry_after <= 6)
        self.assertEqual(self.client.cached.call_count, 4)
        with patch.object(tr, "time") as clock:
            clock.monotonic.return_value = max(self.client.cooldown.values()) + 1
            self.client.cached = Mock(return_value="恢复")
            self.assertEqual(self.translate(), ("恢复", tr.GOOGLE))

    def test_cancellation_while_waiting_does_not_launch_fallback(self):
        cancelled, release = Event(), Event()
        self.addCleanup(release.set)

        def fetch(*_):
            cancelled.set()
            release.wait(2)
            return "晚到"

        self.client.cached = Mock(side_effect=fetch)
        with self.assertRaises(InterruptedError):
            self.client.translate("Hello", "auto", "", tr.AUTO, lambda: not cancelled.is_set())
        self.client.cached.assert_called_once()
        self.assertFalse(self.client.last)

    def test_no_progress_deadline_does_not_start_late_fallback(self):
        release = Event()
        self.addCleanup(release.set)

        def stalled(name, *_):
            release.wait(2)
            return "迟到", (name, "url")

        attempt = Mock(side_effect=stalled)
        with self.assertRaisesRegex(tr.Unavailable, "连接超时"):
            transport.Transport().first_success(
                [tr.GOOGLE, tr.MOZHI], attempt, lambda: True, overlap=False, budget=0.07
            )
        attempt.assert_called_once()
        self.assertFalse(release.is_set())

    def test_local_terms_and_accepted_cache_do_not_cross_directions_or_providers(self):
        self.client.cached = Mock(side_effect=["指定引擎", "正文", "另一方向", "指定服务"])
        for engine in (tr.AUTO, tr.OFFLINE_PACK):
            self.assertEqual(self.translate("Open file", engine), ("打开文件", "本地词条"))
        self.client.cached.assert_not_called()
        self.assertEqual(self.translate("Open file", tr.GOOGLE), ("指定引擎", tr.GOOGLE))
        self.assertEqual(self.translate()[0], "正文")
        self.client._pause((tr.GOOGLE, tr._ROUTES[tr.GOOGLE][0]), "服务限流")
        self.assertEqual(self.translate()[0], "正文")
        self.assertEqual(self.client.translate("Hello", "auto", "en", tr.AUTO)[0], "另一方向")
        self.assertEqual(self.translate(engine=tr.MOZHI)[0], "指定服务")
        self.assertEqual(self.client.cached.call_count, 4)

    def test_bad_google_response_cannot_win_and_sessions_are_reused(self):
        with patch.object(transport.requests, "Session") as create:
            response = create.return_value.get.return_value.__enter__.return_value
            response.status_code = 200
            response.json.side_effect = [["error"], [[["译文"]]]]
            for attempt in (1, 2):
                if attempt == 1:
                    with self.assertRaisesRegex(tr.Unavailable, "服务返回异常"):
                        self.client._request(tr.GOOGLE, "endpoint", "Hello", "auto", "zh-CN")
                else:
                    self.assertEqual(
                        self.client._request(tr.GOOGLE, "endpoint", "Hello", "auto", "zh-CN"),
                        "译文",
                    )
            create.assert_called_once()
            self.assertFalse(create.return_value.get.call_args.kwargs["allow_redirects"])

    def test_opt_in_default_and_menu_scope(self):
        self.early.return_value = False
        with patch.object(settings, "_read", return_value=None):
            self.assertFalse(settings.read_flag(settings.EARLY_MOZHI))
        actions = SimpleNamespace(session=SimpleNamespace(engine=tr.GOOGLE))
        self.assertFalse(
            any(row.get("kind") == "check" for row in OverlayActions.engine_rows(actions))
        )
        actions.session.engine = tr.AUTO
        check = next(
            r for r in OverlayActions.engine_rows(actions) if r.get("label") == "慢时并行发送"
        )
        self.assertFalse(check["selected"])
        with patch.object(settings, "write_flag") as save:
            check["command"]()
            save.assert_called_once_with(settings.EARLY_MOZHI, True)
