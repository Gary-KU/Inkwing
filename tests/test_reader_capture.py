"""Validate the reader's capture boundaries without reading the desktop."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

from PIL import Image, ImageDraw

from crow_overlay_app.config import language
from crow_overlay_app.ui.core.theme import THEMES, font, px, tokens
from crow_overlay_app.ui.reader import hud, inline


class ReaderCaptureTests(TestCase):
    def setUp(self) -> None:
        self.native = self.enterContext(patch.object(inline, "win32"))
        self.native.flush.return_value = 0
        self.native.virtual_screen.return_value = (0, 0, 800, 620)
        self.native.monitor_work_area.return_value = (0, 0, 800, 600)
        self.native.layered_window.side_effect = [10, 11, 12, 13, 14]
        self.native.place.return_value = True
        self.native.set_capture.return_value = True
        self.screen = Image.new("RGB", (700, 80), "#202124")
        self.grab = self.enterContext(patch.object(inline, "grab_region", return_value=self.screen))
        self.snipping = self.enterContext(
            patch.object(inline.orb_host, "capture_active", return_value=False)
        )
        self.root = Mock()
        self.hud = Mock(theme=tokens(THEMES[1]), bounds=None, handle=15)
        self.view = inline.Inline(self.root, self.hud)
        self.view.on_change = Mock()

    def show(self) -> None:
        count = self.view.show(
            (100, 100, 320, 180),
            self.screen.crop((0, 0, 220, 80)).convert("L"),
            {1: (8, 15, 157, 35)},
            {1: "Return the cached value"},
            "# ",
            0.95,
        )
        self.assertEqual(count, 1)

    def test_automatic_notes_keep_context_instead_of_covering_surrounding_code(self):
        self.view.show(
            (100, 100, 320, 180), self.screen.crop((0, 0, 220, 80)).convert("L"),
            {1: (8, 15, 157, 35)}, {1: "Loading"}, "# ", 0.7, pending=True,
        )
        count = self.view.refresh(self.view.boxes, {1: "Return the cached value"}, "# ", 1)
        self.assertEqual(count, 1)
        self.assertFalse(self.view.focus.windows)
        self.native.layered_window.assert_called_once()
        self.assertGreater(self.view.hover_area[2], 320)
        self.view.check()
        self.hud.follow_pointer.assert_called_once_with(self.view.hover_area)

    def test_note_alignment_never_crosses_an_occupied_gap(self):
        boxes = {1: (8, 12, 210, 32), 2: (8, 48, 110, 68)}
        def positions():
            layer, count = inline.render(
                self.screen, boxes, {1: "First", 2: "Second"}, "# ", 1, plain=True
            )
            self.assertEqual(count, 2)
            return [layer.crop((0, y, 700, y + 36)).getbbox()[0] for y in (4, 40)]

        a, b = positions()
        self.assertEqual(a, b)
        ImageDraw.Draw(self.screen).rectangle((245, 45, 248, 65), fill="white")
        a, b = positions()
        self.assertLess(b, a)

    def test_layers_are_visible_except_during_an_intersecting_internal_read(self):
        self.show()
        capture = self.native.set_capture
        self.assertEqual(
            capture.call_args_list, [call(hwnd, include=True) for hwnd in range(10, 15)]
        )
        self.hud.bounds = (330, 105, 490, 147)
        capture.reset_mock()

        def read(box):
            self.assertEqual(box, (100, 100, 800, 180))
            # Only the right-hand frost band intersects the extended line-end region.
            self.assertEqual(
                capture.call_args_list, [call(hwnd, include=False) for hwnd in (10, 14, 15)]
            )
            self.native.flush.assert_called_once_with()
            return self.screen

        self.grab.side_effect = read
        self.view.check()
        self.assertEqual(
            capture.call_args_list[3:], [call(hwnd, include=True) for hwnd in (15, 14, 10)]
        )
        self.native.destroy_window.assert_not_called()
        self.view.on_change.assert_not_called()

    def test_pending_hud_is_excluded_before_sampling_the_right_margin(self):
        self.hud.bounds = (330, 105, 490, 147)
        self.show()
        self.assertEqual(
            self.native.set_capture.call_args_list[:2],
            [call(15, include=False), call(15, include=True)],
        )

    def test_snipper_pauses_checks_then_real_source_movement_still_detaches(self):
        self.show()
        self.snipping.return_value = True
        self.native.set_capture.reset_mock()
        self.grab.reset_mock()
        for _ in range(3):
            self.view.check()
        self.grab.assert_not_called()
        self.native.set_capture.assert_not_called()
        self.root.after.assert_called_with(220, self.view.check)
        self.snipping.return_value = False
        ImageDraw.Draw(self.screen).rectangle((10, 17, 70, 34), fill="white")
        self.view.check()
        self.view.on_change.assert_not_called()
        self.view.check()
        self.view.on_change.assert_called_once_with()
        self.assertIsNone(self.view.window)

    def test_read_error_restores_all_handles_and_falls_back_to_hud(self):
        self.show()
        self.hud.bounds = (330, 105, 490, 147)
        self.grab.side_effect = OSError
        self.native.set_capture.reset_mock()
        self.view.check()
        self.assertEqual(
            self.native.set_capture.call_args_list[-3:],
            [call(hwnd, include=True) for hwnd in (15, 14, 10)],
        )
        self.view.on_change.assert_called_once_with()
        self.assertEqual(self.native.destroy_window.call_count, 5)
        self.hud.hide.assert_not_called()

    def test_denied_exclusion_never_samples_a_composited_frame(self):
        self.show()
        self.grab.reset_mock()
        self.native.set_capture.side_effect = [True, False, True]
        self.view.check()
        self.native.set_capture.assert_called_with(10, include=True)
        self.grab.assert_not_called()
        self.view.on_change.assert_called_once_with()

    def test_failed_hud_restore_still_restores_the_other_layers(self):
        self.show()
        self.hud.bounds = (330, 105, 490, 147)
        self.native.set_capture.side_effect = [True, True, True, OSError, True, True]
        self.view.check()
        self.hud.hide.assert_called_once_with()
        self.native.set_capture.assert_called_with(10, include=True)
        self.view.on_change.assert_called_once_with()
        self.assertIsNone(self.view.window)


class ReaderHudTests(TestCase):
    def test_fade_only_for_completed_notes_and_restore_on_pointer_return(self):
        reader = Mock(theme=THEMES[1])
        reader.root.winfo_pointerxy.return_value = (20, 20)
        view = hud.InlineHUD(reader)
        view.bounds = (20, 49, 150, 85)
        view.handle = 42
        view.fade = Mock(target=0.95)
        view.auto_hide = Mock()
        view.auto_hide.visible.side_effect = (False, True)
        region = (0, 0, 300, 40)
        with (
            patch.object(hud.win32, "click_through") as through,
            patch.object(hud.win32, "make_tool_window") as tool,
        ):
            view.follow_pointer(region)
            view.fade.set.assert_not_called()
            view.transient = True
            view.follow_pointer(region)
            view.fade.set.assert_called_once_with(0, 0.15)
            view.fade.target = 0
            view.follow_pointer(region)
            view.fade.set.assert_called_with(view.theme.reader_alpha / 100, 0.15)
            self.assertEqual(through.call_args_list, [call(42, True), call(42, False)])
            tool.assert_called_once_with(42)

    def test_stationary_pointer_at_small_selection_end_does_not_pin_controls(self):
        with patch("crow_overlay_app.ui.core.immersive.time.monotonic", return_value=10) as clock:
            auto = hud.InlineHUD(Mock()).auto_hide
            args = ((0, 0, 80, 40), (0, 48, 230, 86), 80, 40)
            self.assertTrue(auto.visible(*args))
            clock.return_value = 12
            self.assertFalse(auto.visible(*args))

    def test_external_capture_includes_status_and_expanded_detail(self):
        reader = Mock(theme=THEMES[1])
        reader.root.winfo_fpixels.return_value = 120
        view = hud.InlineHUD(reader)
        with (
            patch.object(hud.tk, "Toplevel") as create,
            patch.object(hud.tk, "Label"),
            patch.object(hud.ImageTk, "PhotoImage"),
            patch.object(hud, "win32") as native,
        ):
            native.get_hwnd.return_value = 23
            native.monitor_work_area.return_value = (-1920, 0, 0, 1080)
            for height, detail in ((48, ""), (125, "An explanation")):
                create.return_value.winfo_reqheight.return_value = height
                view.display((-1840, 120, -780, 340), "Notes", detail)
                self.assertEqual(view.bounds, (-1840, 350, -1840 + view.row.width, 350 + height))
                self.assertEqual(view.expanded, bool(detail))
            self.assertEqual(native.set_capture.call_args_list, [call(23, include=True)] * 2)
            for tool in ("status", "open", "close"):
                x, y = view.row.rect(tool).center
                view._click(SimpleNamespace(x=x, y=y))
            self.assertEqual(reader.show.call_count, 2)
            reader.dismiss_hud.assert_called_once_with()
            view.hide()
            self.assertIsNone(view.bounds)

    def test_title_and_action_fit_each_language_at_fractional_dpi(self):
        theme = tokens(THEMES[2])
        for locale in language.NAMES:
            with patch.object(language, "_current", locale):
                for scale in (1, 1.25, 1.5, 2):
                    title = language.ui("本地提示 · AI 解读中")
                    row = hud.hud_layout(title, theme, scale)
                    unit = hud.AA * scale
                    face = font(px(theme.type.small, unit), True)
                    self.assertLess(
                        38 + face.getlength(title) / unit, row.rect("status").right / scale
                    )
                    left, _, right, _ = row.rect("open")
                    self.assertLess(
                        face.getlength(language.ui("展开")) / unit + 24, (right - left) / scale
                    )
                    self.assertEqual(hud.hud_image(row, theme).getpixel((0, 0))[3], 0)
