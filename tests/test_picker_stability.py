"""Check Alt+X hint rendering and stacking with no live desktop or input hooks."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

from crow_overlay_app.config.view_modes import REPLACE
from crow_overlay_app.platform import win32
from crow_overlay_app.translate.engine import AUTO
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.ui.core.theme import THEMES, tokens
from crow_overlay_app.ui.core.tool_layout import layout
from crow_overlay_app.ui.overlay import selection, toolbar


class HintTests(TestCase):
    def setUp(self) -> None:
        self.root = Mock()
        self.root.winfo_fpixels.return_value = 144
        self.session = TranslationSession(AUTO, REPLACE, phase="pick")
        self.actions = Mock(spec=toolbar.ToolbarActions)
        self.actions.toolbar_state.return_value = toolbar.ToolbarState(
            notice="", hint="", retrying=False, code_ready=True, capture=False,
            menu_open=False, dragging=False, adjusting=False, replacing=False,
            layer_visible=False, focus_dark=None,
        )
        self.enterContext(patch.object(toolbar.settings, "read_flag", return_value=False))
        self.enterContext(patch.object(toolbar, "floating_window", side_effect=[Mock(), Mock()]))
        self.enterContext(patch.object(toolbar.tk, "Canvas"))
        self.enterContext(patch.object(toolbar.tk, "Label"))
        self.photo = self.enterContext(
            patch.object(toolbar.ImageTk, "PhotoImage", side_effect=lambda image: image)
        )
        self.view = toolbar.ToolbarView(
            self.root, self.session, tokens(THEMES[0]), Mock(), self.actions
        )
        self.mapped = SimpleNamespace(widget=self.view.window)

    def test_static_hint_ignores_pointer_and_old_blink_callbacks(self) -> None:
        view = self.view
        view.paint()
        for _ in range(3):
            view.toolbar_mapped(self.mapped)
            view.over_toolbar(SimpleNamespace(x=822, y=40, type=toolbar.tk.EventType.Motion))
            view.wink()
            view.bird()
            view.paint()
        self.root.after.assert_not_called()
        self.actions.toolbar_state.assert_not_called()
        self.photo.assert_called_once()
        view.canvas.delete.assert_called_once_with("all")
        view.canvas.create_image.assert_called_once()

    def test_hint_tracks_scale_theme_and_live_mode_without_mutating_cached_art(self) -> None:
        view = self.view
        row = layout("pick", compact=False, scale=1.5)
        cached = toolbar.render(row, THEMES[0], live=False)
        original = cached.tobytes()
        view.paint()
        self.assertEqual(cached.tobytes(), original)
        self.assertNotEqual(view.canvas.toolbar.tobytes(), original)
        for scale in (1, 1.25, 2):
            self.root.winfo_fpixels.return_value = scale * 96
            view.paint()
            row = layout("pick", compact=False, scale=scale)
            self.assertEqual(view.canvas.toolbar.size, row.size)
            self.assertEqual(view.tool_at(*row.rect("close").center), "close")
        self.session.live = True
        view.paint()
        view.apply_theme(tokens(THEMES[1]))
        view.paint()
        view.paint()
        self.assertEqual(self.photo.call_count, 6)

    def test_home_blink_is_cancelled_and_normal_toolbar_resumes_after_pick(self) -> None:
        view = self.view
        self.session.phase = "idle"
        view.paint()
        view.toolbar_mapped(self.mapped)
        self.root.after.assert_called_once_with(2400, view.wink)
        view.reset_interaction()
        self.root.after_cancel.assert_called_once_with(self.root.after.return_value)
        self.session.phase = "pick"
        view.paint()
        view.toolbar_mapped(self.mapped)
        self.session.phase = "run"
        view.paint()
        view.toolbar_mapped(self.mapped)
        self.root.after.assert_any_call(45, view.interaction)
        view.wink()
        self.root.after.assert_any_call(130, view.bird)
        self.root.after.assert_called_with(4100, view.wink)


def pointer(x: int, y: int) -> SimpleNamespace:
    return SimpleNamespace(x_root=x, y_root=y)


class PickerStackTests(TestCase):
    def setUp(self) -> None:
        self.root = Mock()
        self.actions = Mock(spec=selection.PickerActions)
        self.actions.current_translation.return_value = True
        self.session = TranslationSession(AUTO, REPLACE, phase="pick", epoch=7)
        self.hint = Mock(hwnd=2)
        self.native = self.enterContext(patch.object(selection, "win32"))
        self.native.virtual_screen.return_value = (-1920, -200, 3840, 1280)
        self.native.get_hwnd.side_effect = lambda window: window.hwnd
        self.obscured = self.enterContext(
            patch.object(selection.crow_shortcut, "picker_obscured", return_value=False)
        )
        self.enterContext(patch.object(selection, "place"))
        self.inside = self.enterContext(patch.object(selection, "inside", return_value=False))
        self.enterContext(patch.object(selection.tk, "Toplevel", return_value=Mock(hwnd=1)))
        self.enterContext(patch.object(selection.tk, "Canvas"))
        self.picker = selection.SelectionPicker(
            self.root, self.session, self.hint, tokens(THEMES[0]), self.actions
        )

    def test_guard_never_lifts_the_shade_over_the_hint(self) -> None:
        self.picker.show()
        expected = [call(2), call(1, behind=2)]
        self.assertEqual(self.native.raise_window.call_args_list, expected)
        self.root.after.assert_called_once_with(16, self.picker.guard_picker, 7)
        self.native.raise_window.reset_mock()
        self.picker.guard_picker(7)
        self.native.raise_window.assert_not_called()
        self.obscured.return_value = True
        self.picker.guard_picker(7)
        self.assertEqual(self.native.raise_window.call_args_list, expected)
        self.root.after.assert_called_with(30, self.picker.guard_picker, 7)
        self.native.activate_picker.assert_called_once_with(1, -1920, -200, 3840, 1280)
        self.actions.show_picker_hint.assert_called_once()

    def test_short_drag_restores_click_through_then_allows_real_drag(self) -> None:
        self.picker.show()
        self.picker.down(pointer(-50, 65))
        self.hint.withdraw.assert_called_once()
        self.hint.winfo_ismapped.return_value = False
        self.obscured.return_value = True
        self.native.raise_window.reset_mock()
        self.picker.guard_picker(7)
        self.native.raise_window.assert_called_once_with(1)
        self.hint.winfo_ismapped.return_value = True
        self.picker.canvas.grab_current.return_value = self.picker.canvas
        self.picker.up(pointer(-40, 66))
        self.picker.canvas.grab_release.assert_called_once()
        self.assertEqual(self.native.click_through.call_args_list, [call(2), call(2)])
        self.picker.down(pointer(-50, 65))
        self.picker.up(pointer(-240, 8))
        self.actions.start.assert_called_once_with((-240, 8, -50, 65))
        self.picker.end_pick()
        self.native.click_through.assert_called_with(2, False)
        self.native.clear_picker.assert_called_once_with(1)

    def test_close_and_expired_guards_cannot_restart_capture(self) -> None:
        self.inside.return_value = True
        self.native.window_rect.return_value = (100, 40, 700, 100)
        self.actions.hint_tool.return_value = "close"
        self.picker.down(pointer(680, 55))
        self.actions.hint_tool.assert_called_once_with(580, 15)
        self.actions.stop.assert_called_once()
        self.picker.canvas.grab_set.assert_not_called()
        self.picker.guard_picker(6)
        self.actions.current_translation.assert_not_called()
        self.actions.current_translation.return_value = False
        self.picker.guard_picker(7)
        self.obscured.assert_not_called()
        self.root.after.assert_not_called()


class NativeOrderTests(TestCase):
    @patch.object(win32, "_set_pos")
    def test_raise_preserves_geometry_and_activation(self, position: Mock) -> None:
        flags = win32.SWP_NOMOVE | win32.SWP_NOSIZE | win32.SWP_NOACTIVATE
        win32.raise_window(2)
        win32.raise_window(1, behind=2)
        self.assertEqual(position.call_args_list, [
            call(2, win32.HWND_TOPMOST, 0, 0, 0, 0, flags),
            call(1, 2, 0, 0, 0, 0, flags),
        ])
