"""Measure update states in a withdrawn Tk window without scheduling update jobs."""

import tkinter as tk
import unittest
from unittest.mock import Mock, patch

from crow_overlay_app.config import language
from crow_overlay_app.platform import win32
from crow_overlay_app.ui.core import controls
from crow_overlay_app.ui.dialogs import updater
from crow_overlay_app.updates import jobs, release


OFFER = release.Release("99.1.2", "New release\n" * 50, 215_000_000, "a" * 64)


class UpdateSizeTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.enterContext(patch.object(jobs, "enabled", return_value=True))
        self.enterContext(patch.object(jobs, "available", return_value=""))
        self.enterContext(patch.object(win32, "titlebar"))
        self.enterContext(patch.object(updater, "theme_name", return_value="暗夜磨砂"))

    def dialog(self, locale="zh", scale=1, area=(0, 0, 1920, 1080)):
        self.enterContext(patch.object(language, "_current", locale))
        with (
            patch.object(win32, "work_area", return_value=area),
            patch.object(updater, "dpi_scale", return_value=scale),
            patch.object(controls, "dpi_scale", return_value=scale),
        ):
            dialog = updater.UpdateDialog(updater.Updates(self.root, Mock()))
        self.addCleanup(dialog.win.destroy)
        dialog.win.geometry = Mock(wraps=dialog.win.geometry)
        return dialog

    def bounds(self, dialog):
        win = dialog.win
        win.update_idletasks()
        shape, x, y = win.geometry.call_args.args[0].split("+")
        width, height = map(int, shape.split("x"))
        self.assertLessEqual(win.winfo_reqwidth(), width)
        self.assertLessEqual(win.winfo_reqheight(), height)
        return int(x), int(y), width, height

    def test_short_status_and_notes_keep_width_and_origin_in_every_language(self):
        for code in language.NAMES:
            with self.subTest(code=code):
                dialog = self.dialog(code)
                dialog.checked(None)
                x, y, width, height = self.bounds(dialog)
                self.assertLessEqual(width, 410)
                self.assertEqual(int(dialog.detail["height"]), 1)
                dialog.checked(OFFER)
                offer = self.bounds(dialog)
                self.assertEqual(offer[:3], (x, y, width))
                self.assertGreater(offer[3], height)
                self.assertEqual(int(dialog.detail["height"]), 6)
                dialog.ready(OFFER)
                self.assertEqual(self.bounds(dialog)[:3], (x, y, width))

    def test_short_high_dpi_monitor_preserves_controls_and_scrollable_notes(self):
        for code in language.NAMES:
            with self.subTest(code=code):
                dialog = self.dialog(code, 2, (-1280, 20, 0, 690))
                for state in (
                    dialog.checking, lambda: dialog.checked(OFFER), lambda: dialog.downloading(OFFER),
                    lambda: dialog.ready(OFFER), lambda: dialog.failed("integrity"),
                ):
                    state()
                    x, y, width, height = self.bounds(dialog)
                    self.assertGreaterEqual(x, -1280)
                    self.assertGreaterEqual(y, 20)
                    self.assertLessEqual(x + width + 32, 0)
                    self.assertLessEqual(y + height + 80, 690)
                dialog.checked(OFFER)
                self.assertTrue(0 < int(dialog.detail["height"]) < 6)
                self.assertEqual(dialog.detail.get("1.0", "end-1c"), OFFER.notes)
                dialog._scroll("0.0", "0.2")
                self.assertTrue(dialog.scroll.winfo_manager())

    def test_narrow_monitor_stacks_release_link_without_clipping_japanese_buttons(self):
        dialog = self.dialog("ja", 2, (0, 0, 740, 1350))
        dialog.ready(OFFER)
        self.assertLessEqual(self.bounds(dialog)[2], 740 - 64)
        self.assertEqual(dialog.release_link.pack_info()["side"], "top")
        self.assertTrue(dialog.action.winfo_manager())
        self.assertTrue(dialog.cancel.winfo_manager())

    def test_user_move_survives_state_changes_and_progress_never_resizes(self):
        dialog = self.dialog()
        dialog.checking()
        with (
            patch.object(dialog.win, "winfo_ismapped", return_value=True),
            patch.object(win32, "window_rect", return_value=(-1400, 85, -980, 440)),
            patch.object(win32, "monitor_work_area", return_value=(-1920, 0, 0, 1080)),
        ):
            dialog.downloading(OFFER)
            self.assertEqual(self.bounds(dialog)[:2], (-1400, 85))
            dialog.win.geometry.reset_mock()
            dialog.show_progress(137, 250)
            dialog.win.geometry.assert_not_called()

    def test_update_entry_has_one_symbol_across_menus(self):
        for compact in (False, True):
            row = updater.support_row(Mock(), compact=compact)
            self.assertEqual(row["icon"], "refresh")
