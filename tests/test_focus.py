"""Tests for translation-only scrolling, auto-hide and interrupted fades."""

import ctypes as ct
from ctypes import wintypes as wt
from unittest import TestCase
from unittest.mock import Mock, patch

from crow_overlay_app.config import settings
from crow_overlay_app.platform import wheel
from crow_overlay_app.ui.core import immersive


class WheelAndImmersionTests(TestCase):
    @patch.object(settings, "winreg")
    def test_defaults_and_explicit_off(self, registry):
        for name in (settings.LOCK_SCROLL, settings.IMMERSIVE):
            registry.QueryValueEx.side_effect = FileNotFoundError
            self.assertTrue(settings.read_flag(name))
            registry.QueryValueEx.side_effect = None
            settings.write_flag(name, False)
            self.assertEqual(
                registry.SetValueEx.call_args.args[1:], (name, 0, registry.REG_DWORD, 0)
            )
            registry.QueryValueEx.return_value = (0, registry.REG_DWORD)
            self.assertFalse(settings.read_flag(name))

    @patch.object(wheel, "window_at", return_value=37)
    def test_only_wheel_in_selected_root_is_blocked(self, window_at):
        lock = wheel.WheelLock()
        results = []
        point = wt.POINT(-612, 48)
        data = ct.addressof(point)

        def pump(*_):
            callback = hook.call_args.args[1]
            for message in (0x200, 0x201, 0x202, 0x20A, 0x20E):
                results.append(callback(0, message, data))
            results.append(callback(-1, 0x20A, data))
            window_at.return_value = 71  # another application, card or menu
            results.append(callback(0, 0x20A, data))
            return 0

        with (
            patch.object(wheel, "_hook", return_value=99) as hook,
            patch.object(wheel, "_unhook") as unhook,
            patch.object(wheel, "_next", return_value=0),
            patch.object(wheel, "_get", side_effect=pump),
        ):
            lock.select((-630, 33, -590, 65))
            pos = window_at.call_args.args[0]
            self.assertEqual((pos.x, pos.y), (-610, 49))
            lock.enable(True)
            lock.thread.join(1)
            self.assertEqual(results, [0, 0, 0, 1, 1, 0, 0])
            self.assertEqual(window_at.call_count, 4)
            unhook.assert_called_once_with(99)
            lock.close()
            self.assertFalse(lock.active)
            self.assertIsNone(lock.source)

    def test_missing_window_or_failed_hook_passes_through(self):
        lock = wheel.WheelLock()
        self.assertFalse(lock.enable(True))
        with (
            patch.object(wheel, "window_at", return_value=42),
            patch.object(wheel, "_hook", return_value=None),
        ):
            lock.select((0, 0, 30, 30))
            self.assertFalse(lock.enable(True))
            lock.enable(False)
            self.assertFalse(lock.active)
            self.assertEqual(lock.source, 42)
            lock.close()

    def test_hover_margin_includes_top_left_and_excludes_bottom_right(self):
        box = (-100, 100, 30, 130)
        self.assertTrue(immersive.near(box, -120, 80))
        self.assertTrue(immersive.near(box, 49, 149))
        self.assertFalse(immersive.near(box, 50, 149))
        self.assertFalse(immersive.near(box, 49, 150))

    @patch.object(immersive.time, "monotonic")
    def test_idle_cursor_hides_but_approach_or_pin_reveals(self, clock):
        clock.return_value = 0
        control = immersive.AutoHide()
        box = (100, 150, 380, 270)
        bar = (70, 282, 406, 322)
        self.assertTrue(control.visible(box, bar, 379, 269))
        clock.return_value = 2
        self.assertFalse(control.visible(box, bar, 379, 269))
        self.assertTrue(control.visible(box, bar, 360, 240))
        clock.return_value = 5
        self.assertFalse(control.visible(box, bar, 50, 500))
        self.assertTrue(control.visible(box, bar, 240, 302))
        clock.return_value = 8
        self.assertTrue(control.visible(box, bar, 50, 500, hold=True))

    @patch.object(immersive.time, "monotonic")
    def test_reverse_fade_then_cancel_on_close(self, clock):
        clock.return_value = 1
        win = Mock()
        anim = immersive.Fade(win)
        anim.set(0.0, 0.15)
        clock.return_value = 1.075
        win.after.call_args.args[1]()
        self.assertAlmostEqual(anim.alpha, 0.5)
        anim.set(1.0, 0.15)
        win.after_cancel.assert_called_once()
        self.assertAlmostEqual(anim.alpha, 0.5)
        anim.set(1.0)
        self.assertIsNone(anim.job)
        self.assertEqual(anim.alpha, 1)
        self.assertEqual(win.after_cancel.call_count, 2)
