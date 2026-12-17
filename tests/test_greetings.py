"""Local greetings do not change Inkwing's language or query location services."""

from unittest import TestCase
from unittest.mock import patch

from crow_overlay_app.config import greetings
from crow_overlay_app.platform import win32


class GreetingTests(TestCase):
    def test_region_and_script_variants(self):
        for name, expected in (
            ("zh-CN", "你好"),
            ("zh-SG", "你好"),
            ("zh-Hans-HK", "你好"),
            ("zh_Hant", "您好"),
            ("zh-TW", "您好"),
            ("zh-HK", "您好"),
            ("zh-MO", "您好"),
            ("yue-HK", "您好"),
            ("en-SG", "Hello"),
            ("en-IN", "Hello"),
            ("hi-IN", "नमस्ते"),
            ("ta-IN", "வணக்கம்"),
            ("pt-PT", "Olá"),
            (" PT_br ", "Oi"),
            ("ja-JP", "こんにちは"),
            ("ko-KR", "안녕하세요"),
            ("de-DE", "Hallo"),
            ("es-ES_tradnl", "Hola"),
            ("fr-CA", "Bonjour"),
            ("th-TH", "สวัสดี"),
            ("vi-VN", "Xin chào"),
            ("it-IT", "Ciao"),
            ("ar-EG", "مرحبًا"),
            ("und", "Hello"),
            ("", "Hello"),
        ):
            with self.subTest(locale=name):
                self.assertEqual(greetings.greeting(name), expected)

    def test_unknown_format_falls_back_to_display_language(self):
        self.assertEqual(greetings.greeting("unknown", 0x0411), "こんにちは")
        self.assertEqual(greetings.greeting("", 0x0404), "您好")
        self.assertEqual(greetings.greeting("und", 0x0804), "你好")
        self.assertEqual(greetings.greeting("", 0xFFFF), "Hello")
        self.assertEqual(greetings.greeting("en-US", 0x0411), "Hello")

    def test_no_display_lookup_for_known_region(self):
        with (
            patch.object(win32, "user_locale_name", return_value="fr-FR"),
            patch.object(win32, "user_ui_language") as fallback,
        ):
            self.assertEqual(greetings.local_greeting(), "Bonjour")
            fallback.assert_not_called()

    def test_unavailable_windows_settings_do_not_prevent_startup(self):
        with (
            patch.object(win32, "user_locale_name", side_effect=OSError),
            patch.object(win32, "user_ui_language", return_value=0x0412) as language,
        ):
            self.assertEqual(greetings.local_greeting(), "안녕하세요")
            language.side_effect = AttributeError
            self.assertEqual(greetings.local_greeting(), "Hello")

    def test_native_api_writes_a_unicode_buffer_or_returns_zero(self):
        def locale_name(buffer, capacity):
            self.assertEqual(len(buffer), capacity)
            self.assertEqual(capacity, win32.LOCALE_NAME_MAX_LENGTH)
            buffer.value = "zh-Hant-HK"
            return len(buffer.value) + 1

        with patch.object(win32, "_user_locale_name", side_effect=locale_name):
            self.assertEqual(win32.user_locale_name(), "zh-Hant-HK")
        with patch.object(win32, "_user_locale_name", return_value=0):
            self.assertEqual(win32.user_locale_name(), "")
