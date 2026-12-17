"""Exercise screenshot policy and local history without reading any user's screen."""

import gc
import tkinter as tk
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

from crow_overlay_app.platform import shortcut, win32
from crow_overlay_app.ui.core.forms import InsetForm
from crow_overlay_app.ui.core.theme import THEMES, tokens
from crow_overlay_app.ui.overlay.history import History
from crow_overlay_app.ui.overlay.surface import OverlaySurface


class CapturePolicyTests(TestCase):
    def setUp(self):
        self.form = InsetForm()
        self.form.win = Mock()
        self.form._revealing = False
        self.form.key_entry = Mock()
        self.form.key_entry.get.return_value = "dummy"
        self.enterContext(patch.object(win32, "get_hwnd", return_value=55))
        self.capture = self.enterContext(patch.object(win32, "set_capture", return_value=True))
        self.flush = self.enterContext(patch.object(win32, "flush", return_value=0))

    def test_empty_key_and_failed_exclusion_never_show_plaintext(self):
        self.form.key_entry.get.return_value = ""
        self.form.reveal_key()
        self.capture.assert_not_called()
        self.form.key_entry.get.return_value = "dummy"
        self.capture.return_value = False
        self.form.reveal_key()
        self.form.key_entry.configure.assert_not_called()
        self.assertFalse(self.form._revealing)

    def test_reveal_only_until_mask_is_composited(self):
        order = Mock()
        order.attach_mock(self.capture, "capture")
        order.attach_mock(self.flush, "flush")
        order.attach_mock(self.form.key_entry.configure, "key")
        order.attach_mock(self.form.win.update_idletasks, "paint")
        self.form.reveal_key()
        self.form.reveal_key()
        self.form.mask_key()
        self.form.mask_key()
        self.assertEqual(order.mock_calls, [
            call.capture(55, include=False), call.key(show=""), call.key(show="•"),
            call.paint(), call.flush(), call.capture(55, include=True),
        ])

    def test_compositor_error_fails_closed(self):
        self.flush.return_value = -1
        self.form.reveal_key()
        self.form.mask_key()
        self.capture.assert_called_once_with(55, include=False)
        self.form.key_entry.configure.assert_called_with(show="•")

    def test_translation_preference_applies_only_during_a_result(self):
        surface = OverlaySurface.__new__(OverlaySurface)
        surface.session = SimpleNamespace()
        for phase, enabled, expected in (
            ("idle", False, True), ("pick", False, True), ("run", False, False), ("run", True, True)
        ):
            surface.session.phase = phase
            surface.capture_enabled = enabled
            surface.apply_capture(Mock())
            self.capture.assert_called_with(55, expected)

    def test_stacking_guard_yields_only_to_windows_snipping_tool(self):
        with (
            patch.object(shortcut, "_above", return_value=12),
            patch.object(shortcut, "_visible", return_value=True),
            patch.object(shortcut, "_minimized", return_value=False),
            patch.object(win32, "is_click_through", return_value=False),
            patch.object(shortcut.orb_host, "is_snipping_window", side_effect=[True, False]),
        ):
            self.assertFalse(shortcut.picker_obscured(11))
            self.assertTrue(shortcut.picker_obscured(11))


class HistoryTests(TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(gc.collect)
        self.addCleanup(self.root.destroy)
        self.enterContext(patch.object(win32, "titlebar"))
        self.session = SimpleNamespace(history=[])
        self.copied = Mock(return_value="break")

    def test_empty_history_is_read_only(self):
        dialog = History(self.root, self.session, tokens(THEMES[1]), self.copied)
        dialog.copy()
        self.copied.assert_not_called()

    def test_long_history_keeps_snapshot_and_selection_for_copy(self):
        self.session.history = [(str(i), "line\n" + str(i)) for i in range(20)]
        dialog = History(self.root, self.session, tokens(THEMES[0]), self.copied)
        self.session.history.insert(0, ("later", "new"))
        dialog.select(25)
        self.assertEqual(dialog.index, 19)
        self.assertEqual(dialog.preview["state"], "disabled")
        self.assertIn("line\n19", dialog.preview.get("1.0", "end"))
        dialog.copy()
        self.copied.assert_called_once_with("line\n19")
        self.assertNotEqual(dialog.copy_button.title, "break")
        dialog.select(-1)
        self.assertEqual(dialog.index, 0)
