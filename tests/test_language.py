"""Check language choice, display labels and separation from stored protocol values."""

import ast
from pathlib import Path
from string import Formatter
from unittest import TestCase
from unittest.mock import patch

from crow_overlay_app.config import language, providers, settings
from crow_overlay_app.config.english import MESSAGES
from crow_overlay_app.platform import win32
from crow_overlay_app.translate import custom, engine
from crow_overlay_app.ui.core import menu_art, preferences, theme


class TestLanguage(TestCase):
    def setUp(self):
        self.enterContext(patch.object(language, "_current", "zh"))
        self.read = self.enterContext(patch.object(settings, "read_text", return_value=""))
        self.write = self.enterContext(patch.object(settings, "write_text"))

    def test_startup_follows_windows_ui_primary_language(self):
        for code, expected in (
            (0x0804, "zh"),
            (0x1004, "zh"),
            (0x0404, "zh-Hant"),
            (0x0C04, "zh-Hant"),
            (0x1404, "zh-Hant"),
            (0x0409, "en"),
            (0x0411, "ja"),
            (0x0412, "ko"),
            (0x040C, "en"),
        ):
            with (
                self.subTest(code=code),
                patch.object(win32, "user_ui_language", return_value=code),
            ):
                language.initialize([])
                self.assertEqual(language.current(), expected)
                self.assertEqual(language.english(), expected == "en")
        self.write.assert_not_called()

    def test_override_does_not_modify_saved_preference(self):
        self.read.return_value = "en"
        language.initialize(["--lang=zh"])
        self.assertEqual(language.ui("翻译引擎"), "翻译引擎")
        language.initialize([])
        self.assertEqual(language.ui("翻译引擎"), "Translation engine")
        self.write.assert_not_called()

    def test_picking_language_does_not_restart_an_active_window(self):
        with patch.object(preferences.messagebox, "showinfo") as notify:
            choices = preferences.language_row(None)["children"]()
            next(row for row in choices if row["label"] == "English")["command"]()
        self.write.assert_called_once_with(language.PREFERENCE, "en")
        notify.assert_called_once()
        self.assertFalse(language.english())

    def test_english_keeps_engine_names_and_credentials_stable(self):
        language.initialize(["--lang=en"])
        self.read.return_value = "增强自动"
        self.assertEqual(engine.load_engine(), "自动切换")
        for value in ("仅本机翻译", "仅识别文字", "自定义翻译器"):
            self.read.return_value = value
            self.assertEqual(engine.load_engine(), value)
            engine.save_engine(value)
            self.write.assert_called_with(settings.TRANSLATION_ENGINE, value)
        self.assertEqual(custom.OPENAI, "OpenAI 兼容")
        self.assertEqual(language.ui(custom.OPENAI), "OpenAI compatible")
        self.assertEqual(language.model_title(providers.CLI_DEFAULT), "CLI default")
        self.assertEqual(language.model_title("关闭"), "关闭")
        self.assertEqual(language.effort_title("none"), "Off")

    def test_english_windows_without_optional_chinese_fonts(self):
        theme.font.cache_clear()
        self.addCleanup(theme.font.cache_clear)
        load_face = theme.ImageFont.truetype

        def without_yahei(name, size):
            if name.startswith("msyh"):
                raise OSError("missing optional font")
            return load_face(name, size)

        with patch.object(theme.ImageFont, "truetype", side_effect=without_yahei):
            for bold in (False, True):
                face = theme.font(14, bold)
                self.assertEqual(face.getname()[0], "Segoe UI")
                self.assertIs(theme.font(14, bold), face)
            with self.assertRaises(OSError):
                theme.font(14, face="msyh.ttc")

    def test_menu_translates_only_chrome_and_preserves_swatch_keys(self):
        language.initialize(["--lang=en"])
        rows = [
            dict(label="翻译引擎", detail=engine.AUTO),
            dict(label=theme.THEMES[1], icon="swatch"),
            dict(label="原位替换", literal=True),
        ]
        for scale in (1.0, 1.25, 2.0):
            image, hits = menu_art.render(rows, theme.THEMES[0], scale=scale)
            self.assertEqual(len(hits), 3)
            self.assertGreaterEqual(image.width, hits[-1][2])
        layout = menu_art._layout(rows, theme.tokens(theme.THEMES[0]), 4)[2]
        self.assertEqual(layout[0].label, "Translation engine")
        self.assertEqual(layout[0].detail, "Automatic")
        self.assertEqual(layout[1].label, language.ui(theme.THEMES[1]))
        self.assertEqual(layout[1].swatch, theme.tokens(theme.THEMES[1]).swatch)
        self.assertEqual(layout[2].label, "原位替换")
        self.assertEqual(
            language.status_label("服务限流 · 连接超时"), "Rate limited · Timed out"
        )

    def test_all_ui_languages_keep_saved_translation_engine_and_direction(self):
        for code in language.NAMES:
            language.initialize(["--lang=" + code])
            self.assertEqual(language.current(), code)
            self.assertEqual(language.ui("翻译引擎"), language.localized(code, "翻译引擎"))
            self.assertEqual(
                language.status_label("服务限流 · 连接超时"),
                language.ui("服务限流") + " · " + language.ui("连接超时"),
            )
            rows = preferences.language_row(None)["children"]()
            self.assertEqual([r["label"] for r in rows[1:]], list(language.NAMES.values()))
            image, hits = menu_art.render(rows, theme.THEMES[1], scale=1.25)
            self.assertTrue(image.width > 0 and len(hits) == 6)
        self.write.assert_not_called()

    def test_catalog_placeholders_and_literal_coverage(self):
        def fields(text):
            return sorted(
                (name, spec) for _, name, spec, _ in Formatter().parse(text) if name is not None
            )

        for code in language.NAMES:
            if code == "zh":
                continue
            messages = language.catalog(code)
            self.assertEqual(set(messages), set(MESSAGES), code)
            for key, text in messages.items():
                self.assertEqual(fields(key), fields(text), (code, key))
        root = Path(__file__).resolve().parents[1] / "crow_overlay_app"
        for path in root.rglob("*.py"):
            mod = ast.parse(path.read_bytes())
            for node in ast.walk(mod):
                if (
                    isinstance(node, ast.keyword)
                    and node.arg in ("label", "detail")
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                    and any("一" <= c <= "鿿" for c in node.value.value)
                ):
                    self.assertIn(node.value.value, MESSAGES, f"{path.name}:{node.lineno}")
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "ui"
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                ):
                    self.assertIn(
                        node.args[0].value, MESSAGES, f"{path.name} line {node.lineno}"
                    )
