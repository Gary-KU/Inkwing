"""Check the code picker without intercepting the user's desktop, input or screenshots."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

from PIL import ImageDraw

from crow_overlay_app.code_reader.controller import CodeReaderController
from crow_overlay_app.config import language
from crow_overlay_app.ui.core.picker_art import code_hint, corner_grip
from crow_overlay_app.ui.core.theme import THEMES, px, tokens
from crow_overlay_app.ui.reader import selection


class PickerArtTests(TestCase):
    def test_notice_and_cancel_survive_wrapping_in_every_locale(self):
        host = "custom-inference-server." * 3 + "example.org"
        for locale in language.NAMES:
            with (
                self.subTest(locale=locale),
                patch.object(language, "_current", locale),
                patch.object(ImageDraw.ImageDraw, "text", autospec=True) as paint,
            ):
                image = code_hint(tokens(THEMES[0]), 2, host, 640)
                parts = [c.args[2] for c in paint.call_args_list]
                expected = language.ui("松手发送给 {0}    ·    右键取消", host)
                title, cancel = expected.split("    ·    ")
                self.assertEqual("".join(parts[:-2]), title)
                self.assertEqual(parts[-2:], [cancel, "Esc"])
                self.assertLessEqual(image.width, 640)

    def test_manual_hint_and_corner_grips_scale_without_color_key_bleed(self):
        for theme, scale in zip(THEMES, (1, 1.5, 2)):
            palette = tokens(theme)
            hint = code_hint(palette, scale, None, 1920)
            grip = corner_grip(palette, scale)
            self.assertEqual(hint.height, px(44, scale))
            self.assertEqual(grip.width, px(9, scale))
            for image in (hint, grip):
                self.assertEqual(set(image.getchannel("A").tobytes()), {0, 255})


def pointer(x, y):
    return SimpleNamespace(x_root=x, y_root=y)


class CodePickerTests(TestCase):
    def setUp(self):
        controller = self.controller = Mock()
        controller.root.winfo_pointerxy.return_value = (-480, 240)
        controller.root.winfo_fpixels.return_value = 144
        controller.window.theme = THEMES[1]
        controller.provider.return_value = "Codex"
        self.native = self.enterContext(patch.object(selection, "win32"))
        self.native.virtual_screen.return_value = (-1920, -240, 4480, 1680)
        self.native.work_area.return_value = (-1920, -240, 0, 840)
        self.native.get_hwnd.side_effect = lambda window: window.hwnd
        self.shortcuts = self.enterContext(patch.object(selection, "shortcut"))
        self.shortcuts.captures.current.return_value = 11
        self.shortcuts.SelectionEscape.return_value.cancelled.return_value = False
        self.shortcuts.picker_obscured.return_value = False
        layers = [Mock(hwnd=i) for i in (1, 2, 3)]
        self.enterContext(patch.object(selection.tk, "Toplevel", side_effect=layers))
        self.enterContext(patch.object(selection.tk, "Canvas"))
        self.enterContext(patch.object(selection.ImageTk, "PhotoImage"))
        controller.selection = self.picker = selection.CodeSelection(controller, 11, True)
        self.picker.win.grab_current.return_value = self.picker.win
        self.addCleanup(self.picker.close)

    def test_external_capture_includes_all_layers_only_input_surface_takes_clicks(self):
        self.assertEqual(
            self.native.set_capture.call_args_list,
            [call(i, include=True) for i in (1, 2, 3)],
        )
        self.assertEqual(self.native.click_through.call_args_list, [call(2), call(3)])
        self.native.activate_picker.assert_called_once_with(1, -1920, -240, 4480, 1680)
        self.native.work_area.assert_called_once_with(-480, 240)
        left, y, right, _ = self.picker.hint_bounds
        self.assertAlmostEqual((left + right) / 2, -960, delta=1)
        self.assertEqual(y, -240 + 51)
        self.shortcuts.picker_obscured.return_value = True
        self.native.raise_window.reset_mock()
        self.picker.guard()
        self.assertEqual(self.native.raise_window.call_args_list, [call(i) for i in (1, 2, 3)])
        self.picker.win.after.assert_called_with(30, self.picker.guard)

    def test_drag_opens_only_the_shade_and_reuses_art_on_each_motion(self):
        p = self.picker
        p.down(pointer(-840, -60))
        p.drag(pointer(-1060, -230))
        p.drag(pointer(-1080, -220))
        self.native.cutout.assert_called_with(2, p.area, (-1080, -220, -840, -60))
        p.canvas.itemconfigure.assert_any_call("hint", state="hidden")
        p.canvas.coords.assert_any_call(p.strokes[0], 837, 17, 1083, 183)
        self.assertEqual(p.canvas.create_rectangle.call_count, 2)
        self.assertEqual(p.canvas.create_image.call_count, 5)
        self.assertEqual(p.canvas.coords.call_count, 12)

    def test_tiny_drag_can_retry_and_exact_minimum_crop_survives_reverse_drag(self):
        p = self.picker
        for width, height in ((21, 10), (22, 9)):
            p.down(pointer(0, 0))
            p.up(pointer(width, height))
            self.assertIsNone(p.anchor)
            self.native.cutout.assert_called_with(2, p.area, None)
            p.canvas.itemconfigure.assert_any_call("hint", state="normal")
        self.controller.end_selection.assert_not_called()
        self.assertEqual(p.win.grab_release.call_count, 2)
        p.down(pointer(0, 0))
        p.up(pointer(-22, -10))
        self.controller.end_selection.assert_called_once_with((-22, -10, 0, 0))

    def test_close_removes_layers_and_flushes_before_ocr_is_scheduled(self):
        p = self.picker
        order = Mock()
        order.attach_mock(p.win.destroy, "destroy")
        order.attach_mock(self.native.flush, "flush")
        order.attach_mock(self.controller.root.after, "after")
        area = (10, 10, 100, 100)
        CodeReaderController.end_selection(self.controller, area)
        p.close()
        self.assertEqual(order.mock_calls, [
            call.destroy(), call.flush(), call.after(16, self.controller.read_region, area),
        ])
        self.native.clear_picker.assert_called_once_with(1)
        self.shortcuts.SelectionEscape.return_value.close.assert_called_once()
        self.controller.read_region.assert_not_called()

    def test_escape_listener_posts_only_and_stale_callbacks_are_ignored(self):
        p = self.picker
        self.shortcuts.SelectionEscape.call_args.args[0]()
        self.controller.events.put.assert_called_once_with(("cancel_picker", p))
        self.controller.end_selection.assert_not_called()
        self.assertEqual(p.cancel(), "break")
        self.controller.selection = object()
        p.cancel()
        p.guard()
        self.controller.end_selection.assert_called_once_with()

    def test_superseding_translation_and_repeated_code_requests_discard_release(self):
        p = self.picker
        p.down(pointer(10, 10))
        self.shortcuts.captures.current.return_value = 12
        p.guard()
        self.controller.end_selection.assert_called_once_with(background=True)
        self.controller.end_selection.reset_mock()
        self.shortcuts.captures.current.return_value = 13
        p.up(pointer(100, 100))
        self.controller.end_selection.assert_called_once_with(background=True)
        self.assertEqual(self.controller.last_request, 13)
