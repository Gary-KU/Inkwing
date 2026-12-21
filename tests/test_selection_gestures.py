"""Drive the real callback with synthetic coordinates, without installing a system hook."""

import ctypes as ct
import queue
import threading
from ctypes import wintypes as wt
from unittest import TestCase
from unittest.mock import patch

from inkwing.platform import wheel


class SelectionGestureTests(TestCase):
    box = (-120, 15, 80, 50)

    def setUp(self):
        self.events = queue.SimpleQueue()
        self.target = self.enterContext(patch.object(wheel, "window_at", return_value=42))
        self.enterContext(patch.object(wheel, "_peek"))
        self.enterContext(patch.object(wheel, "_get_module", return_value=10))
        self.hook = self.enterContext(patch.object(wheel, "_hook", return_value=11))
        self.unhook = self.enterContext(patch.object(wheel, "_unhook"))
        self.enterContext(patch.object(wheel, "_next", return_value=0))
        self.enterContext(patch.object(wheel, "_metric", return_value=6))
        self.enterContext(patch.object(wheel, "_double_time", return_value=500))
        # Block the message thread until close(), as GetMessageW would.
        quit_event = threading.Event()
        self.enterContext(patch.object(wheel, "_get", side_effect=lambda *_: quit_event.wait(5)))
        self.enterContext(patch.object(wheel, "_post", side_effect=lambda *_: quit_event.set()))
        self.lock = wheel.WheelLock()
        self.addCleanup(self.lock.close)
        self.lock.select(self.box)

    def watch(self, scroll=False):
        self.assertTrue(self.lock.watch_selection(self.box, self.events, dismiss_scroll=scroll))
        self.assertIsInstance(self.lock.selection, wheel.SelectionDismiss)
        return self.lock.selection

    def send(self, message, x=-65, y=28, *, code=0):
        point = wt.POINT(x, y)
        callback = self.hook.call_args.args[1]
        return callback(code, message, ct.addressof(point))

    def test_right_click_requires_a_pair_in_the_exact_selection_on_the_source(self):
        token = self.watch()
        self.assertEqual(self.send(0x205), 0)
        for x, y in ((-121, 15), (-120, 14), (80, 49), (79, 50)):
            self.assertEqual(self.send(0x204, x, y), 0)
            self.assertEqual(self.send(0x205), 0)
        self.target.return_value = 73
        self.assertEqual(self.send(0x204), 0)
        self.target.return_value = 42
        self.assertEqual(self.send(0x205), 0)
        self.assertEqual(self.send(0x204, -120, 15), 1)
        self.assertTrue(self.events.empty())
        self.assertEqual(self.send(0x205, -120, 15), 1)
        self.assertEqual(self.events.get_nowait(), wheel.SelectionAdjust(token))
        self.assertEqual(self.send(0x205), 0)
        self.assertTrue(self.events.empty())

    def test_drag_out_or_window_change_consumes_release_without_adjusting(self):
        self.watch()
        self.assertEqual(self.send(0x204, 79, 49), 1)
        self.assertEqual(self.send(0x205, 80, 49), 1)
        self.assertEqual(self.send(0x204), 1)
        self.target.return_value = 73
        self.assertEqual(self.send(0x205), 1)
        self.assertEqual(self.send(0x205), 0)
        self.target.return_value = 42
        self.assertEqual(self.send(0x204), 1)
        self.target.side_effect = OSError
        self.assertEqual(self.send(0x205), 1)
        self.assertEqual(self.send(0x204), 0)
        self.assertTrue(self.events.empty())

    def test_scroll_passes_through_and_queues_once_per_selection_on_both_axes(self):
        for message in (0x20A, 0x20E):
            token = self.watch(scroll=True)
            self.assertEqual(self.send(message, code=-1), 0)
            self.target.return_value = 73
            self.assertEqual(self.send(message), 0)
            self.assertTrue(self.events.empty())
            self.target.return_value = 42
            self.assertEqual(self.send(message, 350, 140), 0)  # Outside the box.
            self.assertIs(self.events.get_nowait(), token)
            self.assertEqual(self.send(message), 0)
            self.assertEqual(self.send(0x204), 1)
            self.assertEqual(self.send(0x205), 1)
            self.assertEqual(self.events.get_nowait(), wheel.SelectionAdjust(token))
            self.assertTrue(self.events.empty())

    def test_mode_change_drops_old_right_click_and_does_not_replace_the_hook(self):
        old = self.watch()
        self.assertEqual(self.send(0x204), 1)
        new = self.watch(scroll=True)
        self.assertIsNot(new, old)
        self.assertEqual(self.send(0x205), 1)
        self.assertTrue(self.events.empty())
        self.assertEqual(self.send(0x20A), 0)
        self.assertIs(self.events.get_nowait(), new)
        self.hook.assert_called_once()

    def test_wheel_lock_inline_double_click_and_selection_are_independent(self):
        self.lock.enable(True)
        self.lock.watch(self.box, 77, self.events)
        inline = self.lock.gesture
        selection = self.watch()
        self.assertEqual(self.send(0x20E), 1)
        self.target.return_value = 77
        self.assertEqual(self.send(0x20A), 1)
        self.assertEqual(self.send(0x204), 1)
        self.assertEqual(self.send(0x205), 1)
        self.assertEqual(self.events.get_nowait(), wheel.SelectionAdjust(selection))
        selection = self.watch()
        self.target.return_value = 88
        self.assertEqual(self.send(0x20A), 0)
        self.assertEqual(self.send(0x204), 0)
        self.assertEqual(self.send(0x205), 0)
        self.lock.enable(False)
        self.assertTrue(self.lock.active)
        self.target.return_value = 42
        self.assertEqual(self.send(0x20A), 0)
        self.assertTrue(self.events.empty())
        for message in (0x201, 0x202, 0x201, 0x202):
            self.assertEqual(self.send(message), 1)
        self.assertIs(self.events.get_nowait(), inline)
        self.lock.watch()
        self.assertTrue(self.lock.active)
        self.assertIs(self.lock.selection, selection)
        self.assertEqual(self.send(0x204), 1)
        self.assertEqual(self.send(0x205), 1)
        self.assertEqual(self.events.get_nowait(), wheel.SelectionAdjust(selection))
        self.lock.watch_selection()
        self.assertIsNone(self.lock.selection)
        self.assertFalse(self.lock.active)
        self.hook.assert_called_once()
        self.unhook.assert_called_once_with(11)

    def test_right_click_on_a_dual_panel_adjusts_without_intercepting_menus(self):
        token = self.watch()
        self.lock.panel(77, (-120, -45, 80, 5))
        self.target.return_value = 88
        self.assertEqual(self.send(0x204, y=-20), 0)
        self.target.return_value = 77
        self.assertEqual(self.send(0x204, y=-20), 1)
        self.target.return_value = 42
        self.assertEqual(self.send(0x205, y=-20), 1)
        self.assertEqual(self.events.get_nowait(), wheel.SelectionAdjust(token))
        self.lock.panel(0, None)
        self.assertEqual(self.send(0x204, y=-20), 0)

    def test_unregistered_right_click_passes_through_and_reselection_invalidates_tokens(self):
        self.lock.enable(True)
        self.assertEqual(self.send(0x204), 0)
        self.assertEqual(self.send(0x205), 0)
        self.watch()
        self.lock.watch_selection()
        self.assertEqual(self.send(0x20A), 1)
        self.assertEqual(self.send(0x204), 0)
        self.watch()
        self.lock.select(self.box)
        self.assertIsNone(self.lock.selection)
        self.assertFalse(self.lock.active)
        self.assertEqual(self.send(0x204), 0)
        self.assertTrue(self.events.empty())

    def test_missing_source_and_hook_failure_leave_page_interactive(self):
        self.lock.close()
        self.assertFalse(self.lock.watch_selection(self.box, self.events, dismiss_scroll=True))
        self.hook.assert_not_called()
        self.lock.select(self.box)
        self.hook.return_value = None
        self.assertFalse(self.lock.watch_selection(self.box, self.events, dismiss_scroll=True))
        self.assertIsNone(self.lock.selection)
        self.assertFalse(self.lock.active)
        self.assertEqual(self.send(0x204), 0)
        self.assertEqual(self.send(0x20E), 0)
        self.assertTrue(self.events.empty())

    def test_failed_start_and_timed_out_hook_cannot_leave_a_pending_selection(self):
        with patch.object(threading.Thread, "start", side_effect=RuntimeError):
            self.assertFalse(self.lock.watch_selection(self.box, self.events, dismiss_scroll=True))
            self.assertIsNone(self.lock.selection)
        with (
            patch.object(threading.Thread, "start"),
            patch.object(threading.Event, "wait", return_value=False),
        ):
            self.assertFalse(self.lock.watch_selection(self.box, self.events, dismiss_scroll=True))
        self.assertIsNone(self.lock.thread)
        self.assertIsNone(self.lock.selection)
        self.assertFalse(self.lock.active)
        self.hook.assert_not_called()
