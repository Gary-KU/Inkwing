"""Exercise history sizing on hidden Tk widgets and synthetic monitor work areas."""

import gc
import tkinter as tk
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from crow_overlay_app.config import language
from crow_overlay_app.platform import win32
from crow_overlay_app.ui.core import controls, theme
from crow_overlay_app.ui.overlay import history


class _HiddenPanel(tk.Toplevel):
    """Record the requested client rectangle without displaying the test panel."""

    def geometry(self, value: str) -> None:
        size, x, y = value.split("+")
        width, height = size.split("x")
        self.request = tuple(map(int, (width, height, x, y)))
        super().geometry(value)

    def deiconify(self) -> None:
        pass


class HistorySizeTests(TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(gc.collect)
        self.addCleanup(self.root.destroy)
        self.enterContext(patch.object(tk, "Toplevel", _HiddenPanel))
        self.enterContext(patch.object(win32, "titlebar"))
        self.enterContext(patch.object(self.root, "winfo_pointerxy", return_value=(-470, 100)))
        self.area = self.enterContext(patch.object(win32, "work_area"))
        self.area.return_value = (-1920, 0, 0, 1040)
        self.copy = Mock(return_value="break")

    def panel(self, count, scale=1.0, locale="zh"):
        data = [(f"source {i}", f"result {i}") for i in range(count)]
        with (
            patch.object(language, "_current", locale),
            patch.object(history, "dpi_scale", return_value=scale),
            patch.object(controls, "dpi_scale", return_value=scale),
        ):
            return history.History(
                self.root, SimpleNamespace(history=data), theme.tokens(theme.THEMES[1]), self.copy
            )

    def test_empty_and_single_result_do_not_reserve_a_full_list(self):
        empty, single, full = (self.panel(n) for n in (0, 1, 20))
        self.assertFalse(hasattr(empty, "listing"))
        self.assertEqual(empty.win.request[:2], (304, 144))
        self.assertEqual(int(single.listing["height"]), 1)
        self.assertEqual(int(full.listing["height"]), 4)
        self.assertLess(single.win.request[1], full.win.request[1])
        self.assertLess(full.win.request[0], 468)
        self.assertLess(full.win.request[1], 446)

    def test_negative_monitor_origin_short_work_area_and_high_dpi(self):
        for locale, scale in zip(language.NAMES, (1, 1.25, 1.5, 1.75, 2), strict=True):
            with self.subTest(locale=locale, scale=scale):
                self.area.return_value = left, top, right, bottom = (-1280, -180, 0, 530)
                panel = self.panel(20, scale, locale)
                self.area.assert_called_with(-470, 100)
                width, height, x, y = panel.win.request
                self.assertGreaterEqual(x, left)
                self.assertGreaterEqual(y, top)
                self.assertLessEqual(x + width + round(16 * scale), right)
                self.assertLessEqual(y + height + round(40 * scale), bottom)
                self.assertLessEqual(panel.win.minsize()[1], height)
                self.assertLessEqual(panel.win.winfo_reqwidth(), width)
                if scale == 2:
                    self.assertLess(int(panel.listing["height"]), 4)
                panel.win.destroy()

    def test_both_views_scroll_and_copy_keeps_the_complete_translation(self):
        panel = self.panel(20)
        original, result = "Original\n" * 80, "译文\n" * 100
        panel.items = (*panel.items[:-1], (original, result))
        panel.select(19)
        for view in (panel.listing, panel.preview):
            self.assertEqual(view["state"], "disabled")
            self.assertTrue(view.cget("yscrollcommand"))
            view.yview_moveto(1)
            self.assertGreater(view.yview()[0], 0)
        self.assertIn(original, panel.preview.get("1.0", "end"))
        self.assertIn(result, panel.preview.get("1.0", "end"))
        panel.copy()
        self.copy.assert_called_once_with(result)
