"""Exercise the Tk scheduling contract without interacting with live system hotkeys."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from crow_overlay_app.config import settings
from crow_overlay_app.platform import win32
from crow_overlay_app.platform.hotkeys import LIVE, SINGLE
from crow_overlay_app.ui.overlay import toolbar
from tests.overlay_fixture import build_overlay


class SchedulingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = build_overlay()

    def toolbar_view(self) -> toolbar.ToolbarView:
        """Exercise the actual timers and DPI geometry without creating native windows."""
        app = self.app
        with (
            patch.object(settings, "read_flag", return_value=False),
            patch.object(toolbar, "floating_window", side_effect=[Mock(), Mock()]),
            patch.object(toolbar.tk, "Canvas"),
            patch.object(toolbar.tk, "Label"),
        ):
            return toolbar.ToolbarView(app.root, app.session, app.palette, app.card.window, app)

    def test_keys_preserve_newest_ticket_and_only_toggle_escape_on_change(self):
        app = self.app
        app.hotkeys = Mock()
        app.captures.current.return_value = 12
        app.poll_keys()
        app.root.after.assert_called_once_with(32, app.poll_keys)
        app.hotkeys.set_active.assert_not_called()

        app.captures.acquire.return_value = True
        app.begin = Mock(wraps=app.begin)
        app.keys.put((SINGLE, 10))
        app.keys.put((LIVE, 12))
        app.poll_keys()
        app.poll_keys()
        app.begin.assert_called_once_with(True, 12)
        app.captures.acquire.assert_called_once_with(12)
        app.picker.show.assert_called_once()
        self.assertEqual(app.session.phase, "pick")
        self.assertTrue(app.session.live)
        app.hotkeys.set_active.assert_called_once_with(True)
        app.root.after.assert_called_with(10, app.poll_keys)
        app.session.phase = "idle"
        app.poll_keys()
        app.root.after.assert_called_with(10, app.poll_keys)
        app.session.capture_ticket = None
        app.poll_keys()
        app.poll_keys()
        self.assertEqual(app.hotkeys.set_active.call_count, 2)
        app.hotkeys.set_active.assert_called_with(False)
        app.root.after.assert_called_with(32, app.poll_keys)

    def test_idle_result_loop_sleeps_and_selection_arms_only_one_timer(self):
        app = self.app
        flow = app.flow
        flow.poll()
        app.root.after.assert_not_called()
        app.session.phase = "pick"
        flow.ensure_result_poll()
        flow.ensure_result_poll()
        self.assertTrue(flow.polling)
        app.root.after.assert_called_once_with(25, flow.poll)
        app.session.phase = "run"
        flow.poll()
        self.assertEqual(app.root.after.call_count, 2)
        app.root.after.assert_called_with(25, flow.poll)
        app.session.phase = "idle"
        flow.poll()
        self.assertEqual(app.root.after.call_count, 2)
        self.assertFalse(flow.polling)

    @patch.object(win32, "button_down")
    def test_hidden_bar_does_not_query_mouse_until_remapped(self, button):
        app = self.app
        view = self.toolbar_view()
        view.interaction()
        app.session.phase = "run"
        view.window.winfo_ismapped.return_value = False
        view.wink()
        app.session.compact = True
        view.interaction()
        view.wink()
        self.assertFalse(view.tracking)
        app.root.after.assert_not_called()
        app.root.winfo_pointerxy.assert_not_called()
        button.assert_not_called()
        view.window.bind.assert_any_call("<Map>", view.toolbar_mapped, add="+")
        view.window.winfo_ismapped.return_value = True
        for _ in range(2):
            view.toolbar_mapped(SimpleNamespace(widget=view.window))
        self.assertTrue(view.tracking)
        app.root.after.assert_called_once_with(45, view.interaction)

    def test_picker_position_uses_the_same_scale_as_the_toolbar(self):
        app = self.app
        app.session.phase = "pick"
        app.root.winfo_fpixels.return_value = 144
        view = self.toolbar_view()
        view.tool_layout = app.toolbar.tool_layout
        view.tool_layout.return_value = SimpleNamespace(width=840, size=(840, 54))
        app.toolbar.center.side_effect = view.center
        with (
            patch.object(win32, "primary_width", return_value=1920),
            patch.object(win32, "virtual_screen", return_value=(0, 0, 1920, 1080)),
            patch.object(app.surface, "apply_capture") as apply_capture,
        ):
            app.show_picker_hint()
        app.toolbar.show.assert_called_once_with(540, 57, (840, 54))
        apply_capture.assert_called_once_with(app.toolbar.window)

    def test_dragging_a_panel_across_the_primary_origin_does_not_click(self):
        app = self.app
        app.session.phase, app.session.region = "run", (100, 200, 300, 400)
        app.card.window.winfo_ismapped.return_value = False
        app.card.is_body.return_value = False
        app.toolbar.tool_scale = 1.5
        app.toolbar.tool_layout.return_value.size = (300, 50)
        owner = app.toolbar.canvas
        owner.grab_current.return_value = owner
        event = SimpleNamespace(widget=owner, x_root=80, y_root=120, x=30, y=20, state=0)
        with (
            patch.object(win32, "window_rect", return_value=(50, 100, 350, 150)),
            patch.object(win32, "monitor_work_area", return_value=(-1920, 0, 0, 1040)),
            patch.object(win32, "get_hwnd", return_value=42),
            patch.object(win32, "move") as move,
        ):
            self.assertEqual(app.grab(event), "break")
            event.x_root = -460
            app.move(event)
            self.assertTrue(app.drag.active)
            app.release(event)
        move.assert_called_with(42, -490, 100)
        self.assertEqual(app.session.pinned, (-490, 100))
        self.assertFalse(app.drag.active)
        owner.grab_release.assert_called_once()
        app.toolbar.tool_at.assert_not_called()

    def test_capture_error_restores_previous_screenshot_policy(self):
        app = self.app
        app.session.phase = "run"
        with (
            patch.object(app.surface, "capture_windows", return_value=[app.toolbar.window]),
            patch.object(win32, "get_hwnd", return_value=42),
            patch.object(win32, "set_capture", side_effect=[False, True]) as affinity,
            patch("tkinter.messagebox.showwarning") as warning,
        ):
            app.toggle_capture()
        self.assertFalse(app.surface.capture_enabled)
        self.assertEqual([c.args for c in affinity.call_args_list], [(42, True), (42, False)])
        warning.assert_called_once()
