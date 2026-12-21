"""Tool rendering, hit testing and hints must all refer to the same frame."""

import unittest
from unittest.mock import Mock, patch

from PIL import ImageChops

from inkwing.translate.engine import AUTO
from inkwing.translate.session import TranslationSession
from inkwing.ui.core.theme import THEMES, tokens
from inkwing.ui.core.tool_layout import layout
from inkwing.ui.core.toolbar_art import render, tooltip
from inkwing.ui.overlay import toolbar
from inkwing.config.view_modes import MODES, REPLACE


class ToolbarTests(unittest.TestCase):
    def test_compact_tools_and_hints(self):
        row = layout("run", compact=True)
        self.assertEqual(row.size, (370, 40))
        self.assertEqual(tuple(x.name for x in row.tools[:3]), MODES)
        start = 0
        for tool in row.tools:
            self.assertEqual(tool.rect.left, start)
            self.assertGreaterEqual(tool.rect.right - start, 32)
            self.assertTrue(row.hint(tool.name))
            start = tool.rect.right
        self.assertEqual(start, row.width)
        self.assertIn("已开启", row.hint("capture", capture=True))
        self.assertIn("已关闭", row.hint("capture"))
        self.assertIn("继续", row.hint("retry", live=True, paused=True))
        self.assertIn("已复制", row.hint("copy", copied=True))
        self.assertIn("正在翻译", row.hint("retry", waiting=True))

    def test_ocr_and_error_use_the_same_small_bar(self):
        for scale in (1.0, 1.25, 1.5, 2.0):
            translated = layout("run", compact=True, scale=scale)
            row = layout("run", compact=True, scale=scale, ocr=True)
            error = layout("run", compact=True, scale=scale, ocr=True, message=True)
            self.assertEqual(row.size, translated.size)
            self.assertEqual(error.size, row.size)
            self.assertEqual(tuple(tool.name for tool in row.tools[:2]), (REPLACE, MODES[-1]))
            self.assertEqual(row.hint("copy"), "复制原文")
            self.assertEqual(row.rect("copy"), translated.rect("copy"))
            self.assertEqual(error.hit(20), "")
            self.assertEqual(row.rect("close"), error.rect("close"))
            self.assertEqual(render(error, THEMES[1], status="识别失败").size, row.size)

    def test_current_frame_drives_half_open_hit_boxes(self):
        self.enterContext(patch.object(toolbar, "tk"))
        self.enterContext(patch.object(toolbar, "floating_window", side_effect=lambda _: Mock()))
        self.enterContext(patch.object(toolbar.settings, "read_flag", return_value=False))
        self.enterContext(patch.object(toolbar.ImageTk, "PhotoImage", side_effect=lambda img: img))
        root = Mock()
        session = TranslationSession(engine=AUTO, view_mode=REPLACE)
        actions = Mock(spec=toolbar.ToolbarActions)
        actions.toolbar_state.return_value = toolbar.ToolbarState(
            notice="", hint="", retrying=False, code_ready=True, capture=False,
            menu_open=False, dragging=False, adjusting=False, replacing=False,
            layer_visible=False, focus_dark=None,
        )
        view = toolbar.ToolbarView(root, session, tokens(THEMES[0]), Mock(), actions)
        self.assertEqual(view.tool_at(2, 2), "")
        for scale in (0.9, 1.0, 1.25, 1.5, 2.0):
            root.winfo_fpixels.return_value = 96 * scale
            for phase, compact in (("idle", False), ("run", False), ("run", True)):
                row = layout(phase, compact=compact, scale=scale)
                session.phase, session.compact = phase, compact
                view.paint()
                self.assertEqual(view.canvas.toolbar.size, row.size)
                # A queued mode change must not alter hit boxes before the next paint.
                session.phase, session.compact = "pick", False
                self.assertEqual(view.tool_at(-1, 0), "")
                self.assertEqual(view.tool_at(0, -1), "")
                self.assertEqual(view.tool_at(row.width, 0), "")
                self.assertEqual(view.tool_at(0, row.height), "")
                for tool in row.tools:
                    rect = tool.rect
                    self.assertEqual(view.tool_at(rect.left, rect.top), tool.name)
                    self.assertEqual(view.tool_at(rect.right - 1, rect.bottom - 1), tool.name)
                    self.assertEqual(view.tool_at(int(rect.center[0])), tool.name)
                    self.assertNotEqual(view.tool_at(rect.right, rect.top), tool.name)
        pick = layout("pick")
        self.assertEqual(pick.hit(pick.width // 2), "")
        self.assertEqual(pick.hit(pick.width - 5), "close")

    def test_right_click_adjusts_active_translation_and_opens_home_menu(self):
        view = toolbar.ToolbarView.__new__(toolbar.ToolbarView)
        view.session = TranslationSession(AUTO, REPLACE, phase="run")
        view.actions = Mock()
        mouse = Mock()
        view.actions.adjust_selection.return_value = "break"
        self.assertEqual(view.right_click(mouse), "break")
        view.actions.adjust_selection.assert_called_once_with(mouse)
        view.actions.open_options.assert_not_called()
        view.session.phase = "idle"
        view.right_click(mouse)
        view.actions.open_options.assert_called_once_with(mouse)

    def test_pager_gap_and_tooltip_follow_the_layout(self):
        for scale in (1.0, 1.25, 2.0):
            row = layout("run", compact=True, page_index=1, page_count=3, scale=scale)
            self.assertEqual(row.hit(0), "prev")
            gap = row.rect("next").right
            self.assertEqual(row.hit(gap - 1), "next")
            self.assertEqual(row.hit(gap), "")
            self.assertEqual(row.hit(row.rect(REPLACE).left), REPLACE)
            self.assertEqual(render(row, THEMES[1], mode=REPLACE).getpixel((gap + 2, 5))[3], 0)
            tip = tooltip(row.hint("copy"), True, scale)
            bar = (150, 120, 150 + row.width, 120 + row.height)
            area = (0, 0, 1920, 1080)
            x, y = row.tip_position("copy", tip.size, bar, area)
            self.assertAlmostEqual(x + tip.width / 2, bar[0] + row.rect("copy").center[0], delta=1)
            self.assertGreater(y, bar[3])
            x, y = row.tip_position("copy", tip.size, bar, (0, 0, bar[2], bar[3] + 2))
            self.assertLessEqual(y + tip.height, bar[1])

    def test_source_caption_preserves_the_small_toolbar_and_excludes_caption_from_hit_map(self):
        for scale in (1, 1.25, 1.5, 2):
            for page_count in (1, 2):
                plain = layout("run", compact=True, scale=scale, page_count=page_count)
                row = layout("run", compact=True, scale=scale, page_count=page_count, source_line=True)
                self.assertEqual(row.size, plain.size)
                self.assertEqual(row.rect("menu"), plain.rect("menu"))
                first = row.rect(REPLACE)
                self.assertEqual(row.hit(first.left + 10, first.bottom - 1), REPLACE)
                self.assertEqual(row.hit(first.left + 10, first.bottom), "")
                for theme in THEMES:
                    google = render(row, theme, mode=REPLACE, source="Via Google")
                    fallback = render(row, theme, mode=REPLACE, source="Via MyMemory +1")
                    diff = ImageChops.difference(google, fallback).convert("L").point(
                        lambda value: 255 if value >= 8 else 0
                    ).getbbox()
                    self.assertIsNotNone(diff)
                    self.assertGreaterEqual(diff[0], first.left)
                    self.assertGreaterEqual(diff[1], first.bottom)
                    self.assertLessEqual(diff[2], row.rect(MODES[-1]).right)

    def test_hover_and_mode_artwork(self):
        row = layout("run", compact=True)
        for theme in THEMES:
            bars = [render(row, theme, mode=mode) for mode in MODES]
            self.assertEqual(len({bar.tobytes() for bar in bars}), len(MODES))
            self.assertTrue(all(bar.size == row.size for bar in bars))
            self.assertTrue(all(bar.getpixel((0, 0))[3] == 0 for bar in bars))
            hover = render(row, theme, mode=REPLACE, hover="copy")
            diff = ImageChops.difference(bars[0], hover).convert("RGB").getbbox()
            self.assertIsNotNone(diff)
            self.assertGreaterEqual(diff[0], row.rect("copy").left)
            self.assertLessEqual(diff[2], row.rect("copy").right)


if __name__ == "__main__":
    unittest.main()
