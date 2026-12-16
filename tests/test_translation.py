"""Offline checks for translation routing. No credentials or network needed."""

import unittest
from unittest.mock import MagicMock

from crow_overlay_app.translate import engine as tr


class TranslationTests(unittest.TestCase):
    def setUp(self):
        self.worker = tr.Translator()

    def test_auto_fallback_and_cooldown(self):
        self.worker.cached = MagicMock(
            side_effect=[tr.Unavailable(), tr.Unavailable(), "你好", "再见"]
        )
        self.assertEqual(self.worker.translate("Hello", "auto", "", tr.AUTO), ("你好", tr.MOZHI))
        self.worker.translate("Bye", "auto", "", tr.AUTO)
        self.assertEqual(
            [call.args[0] for call in self.worker.cached.call_args_list],
            [tr.GOOGLE, tr.GOOGLE, tr.MOZHI, tr.MOZHI],
        )

    def test_explicit_provider_is_strict(self):
        self.worker.cached = MagicMock(side_effect=tr.requests.Timeout())
        with self.assertRaises(tr.Unavailable):
            self.worker.translate("test", "auto", "", tr.GOOGLE)
        self.assertTrue(all(c.args[0] == tr.GOOGLE for c in self.worker.cached.call_args_list))

    def test_local_and_cancel_do_not_send(self):
        self.worker.cached = MagicMock()
        self.assertEqual(self.worker.translate("原文", "auto", "", tr.LOCAL)[0], "原文")
        with self.assertRaises(InterruptedError):
            self.worker.translate("原文", "auto", "", tr.AUTO, lambda: False)
        self.worker.cached.assert_not_called()

    def test_enhanced_fallback_only_when_enabled(self):
        self.worker.cached = MagicMock(side_effect=tr.Unavailable())
        with self.assertRaises(tr.Unavailable):
            self.worker.translate("test", "auto", "", tr.AUTO)
        self.assertNotIn(tr.MEMORY, [c.args[0] for c in self.worker.cached.call_args_list])
        self.worker.cached.side_effect = [tr.Unavailable()] * 3 + ["测试"]
        self.worker.cooldown.clear()
        self.assertEqual(self.worker.translate("test", "auto", "", tr.ENHANCED)[1], tr.MEMORY)

    def test_rate_limit_stops_repeated_requests(self):
        self.worker.cached = MagicMock(side_effect=tr.Unavailable("服务限流"))
        for _ in range(3):
            with self.assertRaises(tr.Unavailable):
                self.worker.translate("Hello", "auto", "", tr.MEMORY)
        self.worker.cached.assert_called_once()

    def test_byte_limit(self):
        source = "中英 mixed 字符。" * 110
        parts = list(tr.chunks(source, 480))
        self.assertEqual("".join(parts), source)
        self.assertTrue(all(0 < len(p.encode()) <= 480 for p in parts))


if __name__ == "__main__":
    unittest.main()
