"""Check short animation scheduling without relying on desktop timer resolution."""

import unittest
from unittest.mock import Mock, patch

from crow_overlay_app.platform import win32
from crow_overlay_app.ui.core import motion


class MotionTests(unittest.TestCase):
    def setUp(self):
        self.win = Mock()
        self.now = self.enterContext(patch.object(motion, "perf_counter", return_value=0.0))
        self.enabled = self.enterContext(
            patch.object(win32, "animations_enabled", return_value=True)
        )
        self.enterContext(patch.object(win32, "refresh_hz", return_value=60))
        self.begin = self.enterContext(patch.object(win32, "_begin_period", return_value=0))
        self.end = self.enterContext(patch.object(win32, "_end_period"))
        self.clock = motion.Motion(self.win)
        self.addCleanup(self.clock.stop)

    def tick(self, seconds):
        self.now.return_value = seconds
        self.win.after.call_args.args[1]()

    def test_cost_and_late_callbacks_do_not_accumulate_or_spin(self):
        def draw(progress):
            self.now.return_value += 0.004

        self.clock.play("page", 0.3, draw)
        self.assertEqual(self.win.after.call_args.args[0], 13)
        self.tick(0.017)
        self.assertEqual(self.win.after.call_args.args[0], 12)
        self.tick(0.125)
        self.assertEqual(self.win.after.call_args.args[0], 4)
        self.tick(0.4)
        self.assertIsNone(self.clock.timer)
        self.assertEqual(self.win.after.call_count, 3)
        self.end.assert_called_once_with(1)

    def test_retarget_without_queuing_timers(self):
        first, last, toggle = Mock(), Mock(), Mock()
        self.clock.play("page", 0.32, first)
        self.clock.play("switch", 0.15, toggle)
        self.clock.play("page", 0.32, last)
        self.begin.assert_called_once_with(1)
        self.win.after.assert_called_once()
        self.tick(0.16)
        toggle.assert_called_with(1.0)
        first.assert_called_once_with(0.0)
        last.assert_called_with(0.5)
        self.end.assert_not_called()
        self.tick(0.35)
        last.assert_called_with(1.0)
        self.end.assert_called_once_with(1)

    def test_reduce_motion_finishes_existing_tracks(self):
        page, knob = Mock(), Mock()
        self.clock.play("page", 0.32, page)
        self.enabled.return_value = False
        self.clock.play("switch", 0.15, knob)
        page.assert_called_with(1.0)
        knob.assert_called_once_with(1.0)
        self.win.after_cancel.assert_called_once()
        self.end.assert_called_once_with(1)

    def test_failed_precision_request_and_window_destruction(self):
        self.begin.return_value = 97
        self.clock.play("page", 0.32, Mock())
        destroyed = self.win.bind.call_args.args[1]
        destroyed(Mock(widget=Mock()))
        self.win.after_cancel.assert_not_called()
        destroyed(Mock(widget=self.win))
        self.win.after_cancel.assert_called_once()
        self.assertFalse(self.clock.tracks)
        self.end.assert_not_called()

    def test_exception_releases_timer(self):
        draw = Mock(side_effect=[None, RuntimeError("closed")])
        self.clock.play("page", 0.32, draw)
        with self.assertRaises(RuntimeError):
            self.tick(0.1)
        self.assertFalse(self.clock.tracks)
        self.end.assert_called_once_with(1)


class RefreshTests(unittest.TestCase):
    def test_read_refresh_and_release_window_dc(self):
        with (
            patch.object(win32, "_desktop_dc", return_value=77) as acquire,
            patch.object(win32, "_device_caps", side_effect=[0, 1, 60, 90, 144]),
            patch.object(win32, "_release_dc") as release,
        ):
            self.assertEqual([win32.refresh_hz(8) for _ in range(5)], [60, 60, 60, 90, 120])
            release.assert_called_with(8, 77)
            self.assertEqual(release.call_count, 5)
            acquire.return_value = 0
            self.assertEqual(win32.refresh_hz(8), 60)
            self.assertEqual(release.call_count, 5)
