"""Exercise the Tk scheduling contract without interacting with live system hotkeys."""

import queue
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from crow_overlay_app.platform import win32
from crow_overlay_app.platform.hotkeys import LIVE, SINGLE
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.ui.overlay import OverlayController
from crow_overlay_app.ui.selection import SelectionController


class SchedulingTests(unittest.TestCase):
    def setUp(self):
        app = self.app = OverlayController.__new__(OverlayController)
        app.root = Mock()
        app.session = TranslationSession("auto", "inline")
        app.hotkeys = Mock()
        app._escape_active = False
        app.captures = Mock()
        app.captures.current.return_value = 12
        app.keys = queue.Queue()
        app.bar = Mock()
        app._result_timer = app._interaction_timer = app._wink_timer = None
        app.dragging = None
        app.workers = Mock()
        app.workers.results = queue.SimpleQueue()

    def test_keys_preserve_newest_ticket_and_only_toggle_escape_on_change(self):
        app = self.app
        app.poll_keys()
        self.assertEqual(app.root.after.call_args.args[0], 32)
        app.hotkeys.set_active.assert_not_called()

        def start(live, ticket):
            app.session.phase = "pick"
            app.session.capture_ticket = ticket

        app.begin = Mock(side_effect=start)
        app.keys.put((SINGLE, 10))
        app.keys.put((LIVE, 12))
        app.poll_keys()
        app.poll_keys()
        app.begin.assert_called_once_with(True, 12)
        app.hotkeys.set_active.assert_called_once_with(True)
        self.assertEqual(app.root.after.call_args.args[0], 10)
        app.session.phase = "idle"
        app.poll_keys()
        self.assertEqual(app.root.after.call_args.args[0], 10)
        app.session.capture_ticket = None
        app.poll_keys()
        app.poll_keys()
        self.assertEqual(app.hotkeys.set_active.call_count, 2)
        app.hotkeys.set_active.assert_called_with(False)

    def test_idle_result_loop_sleeps_and_selection_arms_only_one_timer(self):
        app = self.app
        app.poll()
        app.root.after.assert_not_called()
        app.session.phase = "pick"
        app.ensure_result_poll()
        app.ensure_result_poll()
        app.root.after.assert_called_once_with(25, app.poll)
        app.session.phase = "run"
        app.poll()
        self.assertEqual(app.root.after.call_count, 2)
        app.session.phase = "idle"
        app.poll()
        self.assertEqual(app.root.after.call_count, 2)
        self.assertIsNone(app._result_timer)

    @patch.object(win32, "button_down")
    def test_hidden_bar_does_not_query_mouse_until_remapped(self, button):
        app = self.app
        app.interaction()
        app.session.phase = "run"
        app.session.compact = True
        app.bar.winfo_ismapped.return_value = False
        app.interaction()
        app.wink()
        app.root.after.assert_not_called()
        app.root.winfo_pointerxy.assert_not_called()
        button.assert_not_called()
        app.bar.winfo_ismapped.return_value = True
        for _ in range(2):
            app.toolbar_mapped(SimpleNamespace(widget=app.bar))
        app.root.after.assert_called_once_with(45, app.interaction)

    @patch.object(win32, "primary_width", return_value=1920)
    def test_picker_position_uses_the_same_scale_as_the_toolbar(self, width):
        view = Mock()
        view.tool_scale = 1.5
        view.tool_layout.return_value.width = 840
        SelectionController.position_picker_hint(view)
        view.position.assert_called_once_with(540, 57)
