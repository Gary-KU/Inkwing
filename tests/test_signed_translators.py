"""Check the official API contracts without using an account or sending text online."""

from hashlib import sha256
from unittest import TestCase
from unittest.mock import Mock, patch

from inkwing.translate import custom, engine, signed
from inkwing.translate.transport import QUOTA, RATE_LIMIT, Unavailable


class OfficialProviderTests(TestCase):
    def profile(self, kind, key="api-secret"):
        return custom.service(kind, "", "", key, "app-42")

    def test_profiles_reject_endpoint_override_and_require_provider_credentials(self):
        for kind, official in signed.ENDPOINTS.items():
            profile = self.profile(kind)
            self.assertEqual(profile.url, official)
            self.assertNotIn(profile.key, repr(profile))
            for url, app_id, key in (
                ("https://example.com", "app", "key"), (official, "", "key"), ("", "app", ""),
            ):
                with self.assertRaises(ValueError):
                    custom.service(kind, url, "", key, app_id)

    def test_baidu_joins_paragraphs_and_matches_published_signing_example(self):
        profile = custom.service(custom.BAIDU, "", "", "12345678", "2015063000000001")
        with (
            patch.object(custom, "_fetch", return_value={
                "trans_result": [{"dst": "苹果"}, {"dst": "水果"}]
            }) as fetch,
            patch.object(signed, "uuid4", return_value=Mock(hex="1435660288")),
        ):
            self.assertEqual(custom.translate(profile, "apple", "en", "zh-CN"), "苹果\n水果")
        url, _, fields = fetch.call_args.args
        self.assertEqual(url, signed.ENDPOINTS[custom.BAIDU])
        self.assertEqual(fields["sign"], "f89f9594663708c1605f3d736d01d2d4")
        self.assertEqual(fields["to"], "zh")
        self.assertNotIn(profile.key, fields.values())
        self.assertEqual(fetch.call_args.kwargs, {"form": True})

    def test_youdao_truncation_language_and_explicit_strict_mode(self):
        source = "中" * 10 + "不发送到线上" + "a" * 10
        profile = self.profile(custom.YOUDAO)
        with (
            patch.object(custom, "_fetch", return_value={"errorCode": "0", "translation": ["Ready"]}) as fetch,
            patch.object(signed, "uuid4", return_value=Mock(hex="nonce")),
            patch.object(signed, "time", return_value=1700000000),
        ):
            self.assertEqual(custom.translate(profile, source, "zh-CN", "en"), "Ready")
        url, _, fields = fetch.call_args.args
        self.assertEqual(url, signed.ENDPOINTS[custom.YOUDAO])
        self.assertEqual((fields["from"], fields["signType"], fields["strict"]), ("zh-CHS", "v3", "true"))
        expected = f"app-42{source[:10]}{len(source)}{source[-10:]}nonce1700000000api-secret"
        self.assertEqual(fields["sign"], sha256(expected.encode()).hexdigest())
        self.assertNotIn(profile.key, fields.values())

    def test_rate_limit_quota_and_failure_stay_on_selected_api(self):
        route = engine.Translator()
        with patch.object(route, "cached", side_effect=AssertionError) as builtin:
            for kind, body, note in (
                (custom.BAIDU, {"error_code": "54003"}, RATE_LIMIT),
                (custom.YOUDAO, {"errorCode": "401"}, QUOTA),
            ):
                with patch.object(custom, "_fetch", return_value=body) as request:
                    with self.assertRaisesRegex(Unavailable, note):
                        route.translate("Ready", "en", "zh-CN", engine.CUSTOM, service=self.profile(kind))
                    request.assert_called_once()
            builtin.assert_not_called()
