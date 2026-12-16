"""Compare the native pixel scan to the original rule and test bilingual panels offline."""

from statistics import median
from unittest import TestCase
from unittest.mock import Mock, patch

from crow_overlay_app.ui import inline, projection, windows
from crow_overlay_app.ui.theme import THEMES, tokens
from PIL import Image


def reference_width(
    gray: Image.Image, left: int, y: int, height: int, size: int
) -> tuple[int, bool]:
    """Original per-pixel rule, retained here for exact comparison."""
    band = gray.crop(
        (left, y - height // 2, min(left + size * 40, gray.width), y - height // 2 + height)
    )
    if band.width < 5:
        return 0, False
    base = median(band.crop((0, 0, 5, band.height)).tobytes())
    pixels = band.load()
    for column in range(band.width):
        if any(abs(pixels[column, row] - base) > 27 for row in range(band.height)):
            return max(0, column - 5), base < 135
    return band.width - 5, base < 135


class WidthTests(TestCase):
    def test_narrow_and_clipped_bands(self):
        for width in (0, 1, 4, 5, 6, 32, 399, 400, 401):
            with self.subTest(width=width):
                image = Image.new("L", (width + 7, 25), 53)
                args = (image, 7, 11, 15, 10)
                self.assertEqual(inline._available_width(*args), reference_width(*args))

    def test_first_obstruction_anywhere_in_the_pill(self):
        for column in (0, 4, 5, 6, 37, 399, 400):
            for row in (0, 9, 17):
                with self.subTest(column=column, row=row):
                    image = Image.new("L", (500, 40), 220)
                    image.putpixel((9 + column, 5 + row), 190)
                    image.putpixel((180, 12), 249)
                    image.putpixel((15, 23), 0)  # Immediately outside the measured band.
                    args = (image, 9, 14, 18, 10)
                    self.assertEqual(inline._available_width(*args), reference_width(*args))

    def test_strict_threshold_on_each_side_of_integer_and_half_integer_medians(self):
        for base in (0, 134, 134.5, 135, 135.5, 255):
            image = Image.new("L", (25, 4), int(base))
            if base != int(base):
                image.paste(int(base) + 1, (0, 0, 5, 2))
            for value in range(256):
                image.putpixel((14, 3), value)
                args = (image, 0, 2, 4, 10)
                self.assertEqual(
                    inline._available_width(*args),
                    reference_width(*args),
                    (base, value),
                )


class BilingualMaterialTests(TestCase):
    def controller(self, mode: str) -> Mock:
        view = Mock()
        view.session.compact = view.session.show = view.allow_shade = True
        view.session.region = (100, 100, 400, 160)
        view.session.original = "Source"
        view.session.answer = "译文"
        view.session.view_mode = mode
        image = Image.new("RGB", (300, 60), "white")
        view.session.cached = (image, [((4, 4, 150, 42), "Source")])
        view.session.layers = (image, None, None)
        view.tokens = tokens(THEMES[0])
        view.tool_scale = 1.0
        view.tool_layout.return_value.size = (336, 40)
        view.workarea.return_value = (0, 0, 1280, 720)
        view.dock.return_value = (100, 220)
        return view

    def test_bilingual_wait_result_and_fallback_keep_the_selection_clear(self):
        for waiting, fallback in ((True, False), (False, False), (True, True), (False, True)):
            view = self.controller(projection.DUAL)
            view.session.busy = waiting
            status = "正在翻译…" if waiting else ""
            positions = None if fallback else ((100, 170), (100, 220))
            with (
                self.subTest(waiting=waiting, fallback=fallback),
                patch.object(windows.geo, "layout", return_value=positions),
                patch.object(windows.ImageTk, "PhotoImage", side_effect=lambda image: image),
                patch.object(windows, "win32"),
            ):
                self.assertTrue(windows.OverlayWindows.draw_layer(view, status))
                self.assertTrue(view.focus_dark)
                self.assertEqual(view.pane.progress, waiting and not fallback)
                self.assertLess(view.pane.image.getpixel((20, 8))[0], 100)
                view.shade.assert_called_once_with(view.workarea.return_value, view.session.region)

    def test_veil_uses_translucent_shadow_and_keeps_cutout(self):
        view = self.controller(projection.DUAL)
        area, region = view.workarea.return_value, view.session.region
        with patch.object(windows, "win32") as native:
            windows.OverlayWindows.shade(view, area, region)
            view.veil.configure.assert_called_once_with(bg=tokens(THEMES[1]).shadow)
            view.veil.attributes.assert_called_once_with("-alpha", 0.43)
            native.cutout.assert_called_once_with(native.get_hwnd.return_value, area, region)

    def test_waiting_toolbar_and_original_replacement_remain_independent(self):
        view = self.controller(projection.DUAL)
        windows.OverlayWindows.wait_view(view)
        self.assertTrue(view.focus_dark)
        view.session.view_mode = projection.REPLACE
        with patch.object(windows.ImageTk, "PhotoImage"), patch.object(windows, "win32"):
            self.assertTrue(windows.OverlayWindows.draw_layer(view))
            self.assertFalse(view.focus_dark)
            view.shade.assert_not_called()
