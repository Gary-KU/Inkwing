"""Offline coverage for the whole-selection interface label shortcut."""

import unittest

from crow_overlay_app.translate.interface_terms import translate_labels


class InterfaceTermsTests(unittest.TestCase):
    def test_common_labels(self):
        labels = "Download\nSettings\nSave as\nOpen File\nOptions\nCancel"
        expected = "下载\n设置\n另存为\n打开文件\n选项\n取消"
        for source in ("en", "auto"):
            with self.subTest(source=source):
                self.assertEqual(translate_labels(labels, source, "zh-CN"), expected)

    def test_preserves_whitespace_line_endings_and_suffixes(self):
        text = "\r\n  Open file... \t\r\n\tSave As …\n \t \n File name: \rOptions：\n"
        expected = "\r\n  打开文件... \t\r\n\t另存为 …\n \t \n 文件名: \r选项：\n"
        self.assertEqual(translate_labels(text, "auto", "zh-CN"), expected)

    def test_lower_sentence_and_title_case(self):
        for text in ("check for updates", "Check for updates", "Check for Updates"):
            with self.subTest(text=text):
                self.assertEqual(translate_labels(text, "en", "zh-CN"), "检查更新")

    def test_requires_effective_chinese_target_and_english_source(self):
        for source, target in (
            ("auto", ""),
            ("en", "auto"),
            ("auto", "en"),
            ("en", "zh-TW"),
            ("fr", "zh-CN"),
            ("zh-CN", "zh-CN"),
            ("", "zh-CN"),
        ):
            with self.subTest(source=source, target=target):
                self.assertIsNone(translate_labels("Open", source, target))

    def test_clipped_adjective_and_whole_electrical_property(self):
        for text, result in (
            ("constant-", "恒定-"),
            ("constant -", "恒定-"),
            ("constant_", "恒定_"),
            ("constant-charge-current-max-microamp", "恒定充电电流上限（微安）"),
            ("constant-charge-voltage-max-microvolt", "恒定充电电压上限（微伏）"),
            ("input_current_limit", "输入电流限制"),
            ("charge current", "充电电流"),
        ):
            with self.subTest(text=text):
                self.assertEqual(translate_labels(text, "auto", "zh-CN"), result)
        for text in (
            "constant",
            "constant - 1",
            "constant-value",
            "thermal_limit()",
            "voltage = 5;",
            "constant-charge-current-max-microamp = <2000000>;",
            "a constant current source",
        ):
            self.assertIsNone(translate_labels(text, "en", "zh-CN"))

    def test_does_not_translate_part_of_a_selection(self):
        for unknown in ("Hello", "Bye", "Good morning", "Test", "Hello world", "自定义", "???"):
            with self.subTest(unknown=unknown):
                self.assertIsNone(translate_labels(f"Open\n{unknown}\nCancel", "auto", "zh-CN"))

    def test_rejects_empty_input_sentences_identifiers_paths_and_numbers(self):
        for text in (
            "",
            " \t\r\n \n",
            "…",
            "Save the file",
            "Open file.",
            "Open file?",
            "Open  file",
            "Save As....",
            "Open::",
            "Ctrl+S",
            "OpenFile",
            "open_file",
            "oPen",
            "OPEN",
            "API",
            "ID",
            "Ｓave",
            "Keyboard shortcuts",
            "Open()",
            "1",
            "Save 2",
            "Settings.json",
            r"C:\Downloads",
            "/home",
            "https://example.invalid/download",
        ):
            with self.subTest(text=text):
                self.assertIsNone(translate_labels(text, "auto", "zh-CN"))
