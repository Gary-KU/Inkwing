"""Windows event routing with no OS input injection and no active hooks."""

import ctypes as ct
import queue
from ctypes import wintypes as wt
from unittest import TestCase
from unittest.mock import Mock, patch

from crow_overlay_app.platform import wheel
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.ui import projection as pr
from crow_overlay_app.ui.overlay import OverlayController


class InlineClickTests(TestCase):
    def setUp(self):
        self.target = self.enterContext(patch.object(wheel, "window_at", return_value=33))
        self.clock = self.enterContext(patch.object(wheel.time, "monotonic", return_value=10.0))
        self.enterContext(patch.object(wheel, "_metric", return_value=6))
        self.enterContext(patch.object(wheel, "_double_time", return_value=500))
        self.box = (-100, 100, 30, 130)
        self.events = queue.Queue()
        self.gesture = wheel.InlineClick(self.box, 33, 44, self.events)

    def tap(self, x=-50, y=110, dx=0, captured=True):
        self.assertEqual(self.gesture.button(0x201, wt.POINT(x, y)), captured)
        self.assertEqual(self.gesture.button(0x202, wt.POINT(x + dx, y)), captured)

    def test_click_region_never_inherits_the_toolbar_hover_margin(self):
        self.tap(-100, 100)
        self.tap(29, 129)
        self.tap(-101, 100, captured=False)
        self.tap(30, 129, captured=False)
        self.tap(29, 130, captured=False)
        self.assertTrue(self.events.empty())

    def test_needs_two_completed_nearby_clicks_in_one_visible_box(self):
        self.tap()
        self.assertTrue(self.events.empty())
        self.clock.return_value += 0.6
        self.tap()
        self.tap(-28)
        self.assertTrue(self.events.empty())
        self.target.return_value = 44
        self.clock.return_value += 0.1
        self.tap(-27)
        self.assertIs(self.events.get_nowait(), self.gesture)
        self.assertTrue(self.events.empty())

    def test_drag_outside_and_other_app_cannot_trigger(self):
        self.tap()
        self.tap(dx=8)
        self.tap()
        self.tap(30, 110, captured=False)
        self.tap()
        self.target.return_value = 55
        self.tap(captured=False)
        self.target.return_value = 33
        self.tap()
        self.assertTrue(self.events.empty())

    def test_wheel_switch_does_not_turn_off_inline_close(self):
        lock = wheel.WheelLock()
        lock.select(self.box)
        result = []
        point = wt.POINT(-50, 110)

        def pump(*_):
            callback = hook.call_args.args[1]
            for msg in (0x020A, 0x0201, 0x0202, 0x0201, 0x0202, 0x020E):
                result.append(callback(0, msg, ct.addressof(point)))
            return 0

        with (
            patch.object(wheel, "_hook", return_value=77) as hook,
            patch.object(wheel, "_unhook"),
            patch.object(wheel, "_next", return_value=0),
            patch.object(wheel, "_get", side_effect=pump),
        ):
            lock.watch(self.box, 44, self.events)
            lock.thread.join(1)
            self.assertEqual(result, [0, 1, 1, 1, 1, 0])
            self.assertEqual(self.events.qsize(), 1)
            lock.close()
            self.assertIsNone(lock.gesture)

    def test_only_current_replacement_may_end_session(self):
        app = OverlayController.__new__(OverlayController)
        app.keys = self.events
        app.stop = Mock()
        app.current_translation = Mock(return_value=True)
        app.session = TranslationSession(
            "auto",
            pr.REPLACE,
            phase="run",
            compact=True,
            answer="测试",
            region=self.box,
            show=True,
            locked=True,
            live=True,
            layers=(object(), None, None),
        )
        app.menu = Mock()
        app.menu.visible.return_value = False
        app.popup = app.dragging = app.adjusting = None
        app.overlay = Mock()
        app.overlay.winfo_ismapped.return_value = True
        app.scroll_lock = Mock(gesture=self.gesture)
        self.events.put(wheel.InlineClick(self.box, 33, 44, self.events))
        app._dispatch_keys()
        app.stop.assert_not_called()
        for field, value in (
            ("view_mode", pr.DUAL),
            ("view_mode", pr.CARD),
            ("show", False),
            ("phase", "pick"),
            ("peeking", True),
        ):
            with patch.object(app.session, field, value):
                self.events.put(self.gesture)
                app._dispatch_keys()
                app.stop.assert_not_called()
        self.tap()
        self.tap()
        app._dispatch_keys()
        app.stop.assert_called_once_with()
