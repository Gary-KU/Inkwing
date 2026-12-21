"""Check selection lifetime at the Tk boundary without sending desktop input."""

import os
import unittest
from unittest.mock import Mock, patch

from inkwing.config import settings, view_modes
from inkwing.platform import hotkeys, orb_host, shortcut, wheel
from inkwing.ui.overlay import surface
from inkwing.ui.overlay.selection import SelectionPicker
from tests.overlay_fixture import build_overlay

BOX = (-40, 130, 260, 190)


class DismissTests(unittest.TestCase):
    def setUp(self):
        self.foreground = self.enterContext(patch.object(orb_host, "foreground", return_value=42))
        self.capture = self.enterContext(patch.object(orb_host, "capture_active", return_value=False))

        def owner(hwnd, pid):
            pid._obj.value = os.getpid() if hwnd == 77 else 9001
            return 1

        self.enterContext(patch.object(orb_host, "_owner", side_effect=owner))
        self.lock = Mock(source=42)
        self.app = app = build_overlay(lock=self.lock)
        app.session.phase = "run"
        app.session.region = BOX
        app.session.capture_ticket = app.captures.current.return_value = 8
        app.surface.select(BOX)
        app.surface.capture_enabled = True

    def test_hint_is_painted_before_mapping_at_the_final_position(self):
        app = self.app
        app.session.phase = "pick"
        app.toolbar.center.return_value = (6, 57)
        app.panels.position = Mock()
        order = Mock()
        order.attach_mock(app.toolbar.reset_bar, "reset")
        order.attach_mock(app.toolbar.paint, "paint")
        order.attach_mock(app.panels.position, "map")
        app.show_picker_hint()
        self.assertEqual([c[0] for c in order.mock_calls], ["reset", "paint", "map"])
        app.panels.position.assert_called_once_with(6, 57)

    def test_focus_loss_ends_pinned_live_capture_even_with_camera_on(self):
        app = self.app
        app.session.live = app.session.locked = app.session.busy = True
        app.session.view_mode = view_modes.DUAL
        app.session.answer = "result"
        epoch = app.session.epoch
        app.translator_settings = Mock()
        self.foreground.return_value = 50
        app.dispatch_keys()
        self.assertEqual(app.session.phase, "idle")
        self.assertFalse(app.session.answer)
        self.assertIsNone(app.session.region)
        self.assertNotEqual(app.session.epoch, epoch)
        self.lock.close.assert_called_once()
        app.workers.cancel.assert_called_once()
        app.translator_settings.close.assert_not_called()
        for window in (app.surface.window, app.surface.veil, app.surface.rim, app.toolbar.window):
            window.withdraw.assert_called_once()
        app.card.hide.assert_called_once()
        app.captures.release.assert_called_once()

    def test_own_windows_and_system_screenshot_are_not_app_switches(self):
        app = self.app
        self.capture.side_effect = lambda hwnd: hwnd == 66
        for hwnd in (42, None, 77, 77, 66, 66, None, 42):
            self.foreground.return_value = hwnd
            app.dispatch_keys()
            self.assertEqual(app.session.phase, "run")
        self.capture.assert_called_once_with(66)
        self.foreground.return_value = 88
        app.dispatch_keys()
        self.assertEqual(app.session.phase, "idle")
        self.foreground.reset_mock()
        app.dispatch_keys()
        self.foreground.assert_not_called()

    def test_selecting_an_inactive_window_allows_focus_to_return_to_the_previous_one(self):
        self.foreground.return_value = 55
        focus = orb_host.SelectionFocus()
        self.assertFalse(focus.left(42))
        self.foreground.return_value = 42
        self.assertFalse(focus.left(42))
        self.foreground.return_value = 55
        self.assertTrue(focus.left(42))

    def test_window_change_during_grab_drops_new_pixels_before_ocr(self):
        def change_window(_):
            self.foreground.return_value = 54
            return Mock()

        app = self.app
        app.surface.grab_source = Mock(side_effect=change_window)
        app.flow.scan(app.session.epoch)
        app.surface.grab_source.assert_called_once_with(BOX)
        app.workers.submit.assert_not_called()
        self.assertEqual(app.session.phase, "idle")

    def test_escape_in_a_running_translation_wins_over_reader_cancellation(self):
        app = self.app
        app.keys.put(hotkeys.ESCAPE)
        with patch.object(shortcut, "cancel_code_picker", return_value=True) as cancel:
            app.dispatch_keys()
            cancel.assert_not_called()
        self.assertEqual(app.session.phase, "idle")

    def test_escape_closes_child_menu_before_ending_the_selection(self):
        app = self.app
        with patch.object(app.menus, "visible", return_value=True), patch.object(app.menus, "back") as back:
            self.assertEqual(app.cancel_selection(Mock()), "break")
            back.assert_called_once()
            self.assertEqual(app.session.phase, "run")
        self.assertEqual(app.cancel_selection(Mock()), "break")
        self.assertEqual(app.session.phase, "idle")

    def test_only_a_current_dismiss_request_can_end_an_in_flight_translation(self):
        app = self.app
        app.session.busy = True
        stale = wheel.SelectionDismiss(BOX, 42, app.keys, dismiss_scroll=True)
        self.lock.selection = wheel.SelectionDismiss(BOX, 42, app.keys, dismiss_scroll=False)
        stale.notify()
        app.dispatch_keys()
        self.assertEqual(app.session.phase, "run")
        self.lock.selection.notify()
        app.dispatch_keys()
        self.assertEqual(app.session.phase, "idle")
        self.assertFalse(app.session.busy)

    def test_right_click_adjusts_in_place_and_retranslates_the_new_bounds(self):
        app = self.app
        app.session.busy = True
        app.session.live = True
        owner = self.lock.selection = wheel.SelectionDismiss(BOX, 42, app.keys, dismiss_scroll=True)
        stale = wheel.SelectionDismiss(BOX, 42, app.keys, dismiss_scroll=True)
        app.keys.put(wheel.SelectionAdjust(stale))
        app.dispatch_keys()
        self.assertFalse(app.surface.resizing)
        app.workers.cancel.assert_not_called()

        with (
            patch.object(app.surface, "draw_rim") as draw,
            patch.object(app.surface, "rim_edge", return_value="se"),
            patch.object(surface, "workarea", return_value=(-200, 0, 520, 380)),
            patch.object(app, "wait_view"),
        ):
            app.keys.put(wheel.SelectionAdjust(owner))
            app.dispatch_keys()
            self.assertTrue(app.surface.resizing)
            self.assertEqual(app.session.phase, "run")
            self.assertEqual(app.session.capture_ticket, 8)
            self.assertEqual(app.session.region, BOX)
            self.assertEqual(draw.call_args.args[0], BOX)
            app.workers.cancel.assert_called_once()
            app.captures.release.assert_not_called()
            app.surface.rim_down(Mock(x_root=260, y_root=190))
            app.surface.rim_up(Mock(x_root=300, y_root=205))

        self.assertFalse(app.surface.resizing)
        self.assertTrue(app.session.live)
        self.assertEqual(app.session.phase, "run")
        self.assertEqual(app.session.region, (-40, 130, 300, 205))
        self.assertEqual(app.session.capture_ticket, 8)
        app.captures.release.assert_not_called()
        app.root.after.assert_any_call(32, app.flow.scan, app.session.epoch)

    def test_right_click_resets_an_initial_drag_without_ending_the_picker(self):
        picker = SelectionPicker.__new__(SelectionPicker)
        picker.session = self.app.session
        picker.session.phase = "pick"
        picker.actions = Mock()
        picker.canvas = Mock()
        picker.canvas.grab_current.return_value = picker.canvas
        picker._show_hint = Mock()
        picker.anchor = (120, 80)
        self.assertEqual(picker.reset_drag(), "break")
        self.assertIsNone(picker.anchor)
        picker.canvas.grab_release.assert_called_once()
        picker.canvas.delete.assert_called_once_with("all")
        picker._show_hint.assert_called_once()
        picker.actions.stop.assert_not_called()
        self.assertEqual(picker.session.phase, "pick")

    def test_scrolling_can_keep_the_answer_and_hide_stale_inline_pixels(self):
        app = self.app
        app.session.result_ready = True
        app.session.answer = "译文"
        app.set_scroll_mode(settings.SCROLL_ALLOW)
        owner = self.lock.selection = wheel.SelectionDismiss(BOX, 42, app.keys, dismiss_scroll=False)
        app.keys.put(wheel.SelectionScrolled(owner))
        with patch.object(app.panels, "dock_bar") as compact:
            app.dispatch_keys()
            compact.assert_called_once()
        self.assertTrue(app.session.source_moved)
        self.assertEqual(app.session.answer, "译文")
        self.assertEqual(app.session.phase, "run")
        app.card.draw_card.assert_not_called()

    def test_mode_change_updates_the_live_hook_without_cancelling_inline_double_clicks(self):
        app = self.app
        self.lock.watch_selection.assert_called_once_with(
            BOX, app.keys, dismiss_scroll=True, lock_scroll=False, keep_scroll=False, preserve=False
        )
        app.set_scroll_mode(settings.SCROLL_LOCK)
        self.assertEqual(self.lock.watch_selection.call_count, 1)
        app.session.result_ready = True
        app.surface.refresh_scroll()
        for mode in settings.SCROLL_MODES:
            app.set_scroll_mode(mode)
            self.lock.watch_selection.assert_called_with(
                BOX, app.keys,
                dismiss_scroll=mode == settings.SCROLL_DISMISS,
                lock_scroll=mode == settings.SCROLL_LOCK,
                keep_scroll=mode == settings.SCROLL_ALLOW,
                preserve=False,
            )
        self.lock.watch.assert_not_called()
        self.lock.close.assert_not_called()
