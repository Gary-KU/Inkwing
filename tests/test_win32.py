"""Window policy regressions without launching the GUI or reading the screen."""

import ctypes as ct
import unittest
from unittest.mock import patch
from uuid import uuid4

from crow_overlay_app.platform import shortcut, win32


class Win32Tests(unittest.TestCase):
    def test_binding_does_not_load_dll_before_first_call(self):
        with patch.object(win32, "_library") as library:
            metric = win32.user_api("GetSystemMetrics", ct.c_int, ct.c_int)
            library.assert_not_called()
            metric(win32.SM_CXSCREEN)
            metric(win32.SM_CYSCREEN)
            library.assert_called_once_with("user32")
            library.return_value.__getitem__.assert_called_once_with("GetSystemMetrics")

    def test_capture_switch_is_lazy_and_shared(self):
        with patch.object(shortcut, "CaptureSwitch") as factory:
            session = shortcut._SessionSwitch()
            factory.assert_not_called()
            session.current()
            session.release()
            factory.assert_called_once_with()
            factory.return_value.release.assert_called_once_with()

    def test_click_through_preserves_other_styles(self):
        base = win32.WS_EX_LAYERED | win32.WS_EX_TOOLWINDOW
        full = base | win32.WS_EX_NOACTIVATE | win32.WS_EX_TRANSPARENT
        with (
            patch.object(win32, "_get_style", side_effect=[base, full]),
            patch.object(win32, "_set_style") as setter,
        ):
            win32.click_through(10)
            setter.assert_called_with(10, win32.GWL_EXSTYLE, full)
            win32.click_through(10, False)
            setter.assert_called_with(10, win32.GWL_EXSTYLE, base)

    def test_capture_protection_defaults_to_exclusion(self):
        with patch.object(win32, "_set_capture") as setter:
            win32.set_capture(7)
            setter.assert_called_with(7, win32.WDA_EXCLUDEFROMCAPTURE)
            win32.set_capture(7, include=True)
            setter.assert_called_with(7, win32.WDA_NONE)

    def test_auto_reset_event_can_signal_existing_instance(self):
        name = "Local\\CrowEventTest" + uuid4().hex
        first, existing = win32.create_event(name)
        self.addCleanup(win32.close_handle, first)
        self.assertFalse(existing)
        second, existing = win32.create_event(name)
        self.addCleanup(win32.close_handle, second)
        self.assertTrue(existing)
        self.assertTrue(win32.notify(name))
        self.assertTrue(win32.signalled(first))
        self.assertFalse(win32.signalled(second))
