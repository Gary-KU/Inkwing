"""Compare the native pixel scan to the original rule and test bilingual panels offline."""

from queue import Queue
from statistics import median
from unittest import TestCase
from unittest.mock import Mock, patch

from PIL import Image

from crow_overlay_app.config import view_modes
from crow_overlay_app.platform.wheel import WheelLock
from crow_overlay_app.translate.engine import AUTO
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.ui.core.theme import THEMES, tokens
from crow_overlay_app.ui.overlay import surface
from crow_overlay_app.ui.overlay.policy import OverlayPolicy
from crow_overlay_app.ui.reader import inline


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
    """Exercise real layer positioning and artwork without a Tk or Win32 desktop."""

    area = (0, 0, 1280, 720)
    bar_size = (336, 40)

    def setUp(self) -> None:
        self.native = self.enterContext(patch.object(surface, "win32"))
        self.enterContext(patch.object(surface, "tk"))
        self.enterContext(patch.object(surface, "floating_window", side_effect=lambda _: Mock()))
        self.enterContext(patch.object(surface, "place"))
        self.enterContext(patch.object(surface, "workarea", return_value=self.area))
        self.enterContext(patch.object(surface.settings, "read_flag", return_value=False))
        self.enterContext(patch.object(view_modes, "capture_enabled", return_value=False))
        self.enterContext(patch.object(surface.ImageTk, "PhotoImage", side_effect=lambda img: img))

    def make_surface(self) -> surface.OverlaySurface:
        root = Mock()
        root.winfo_fpixels.return_value = 96
        image = Image.new("RGB", (300, 60), "white")
        session = TranslationSession(
            engine=AUTO,
            view_mode=view_modes.DUAL,
            phase="run",
            compact=True,
            region=(100, 100, 400, 160),
            original="Source",
            answer="译文",
            cached=(image, [((4, 4, 150, 42), "Source")]),
            layers=(image, None, None),
        )
        return surface.OverlaySurface(
            root,
            session,
            tokens(THEMES[0]),
            OverlayPolicy(persist=False),
            Mock(spec=surface.SurfaceActions),
            Queue(),
            (Mock(), Mock()),
            Mock(spec=WheelLock),
        )

    def test_bilingual_wait_result_and_fallback_keep_the_selection_clear(self):
        for waiting, fallback in ((True, False), (False, False), (True, True), (False, True)):
            view = self.make_surface()
            view.session.busy = waiting
            status = "正在翻译…" if waiting else ""
            positions = None if fallback else ((100, 170), (100, 220))
            with (
                self.subTest(waiting=waiting, fallback=fallback),
                patch.object(surface.geo, "layout", return_value=positions),
                patch.object(view, "shade", wraps=view.shade) as shade,
            ):
                anchor = view.draw_layer(self.bar_size, status)
                self.assertIsNotNone(anchor)
                if positions:
                    self.assertEqual(anchor, positions[1])
                self.assertTrue(view.focus_dark)
                self.assertEqual(view.progress, waiting and not fallback)
                self.assertLess(view.image.getpixel((20, 8))[0], 100)
                shade.assert_called_once_with(self.area, view.session.region)
                self.assertEqual(view.opening, view.session.region)

    def test_veil_uses_translucent_shadow_and_keeps_cutout(self):
        view = self.make_surface()
        view.shade(self.area, view.session.region)
        view.veil.configure.assert_called_once_with(bg=tokens(THEMES[1]).shadow)
        view.veil.attributes.assert_called_with("-alpha", 0.43)
        self.native.cutout.assert_called_once_with(
            self.native.get_hwnd.return_value, self.area, view.session.region
        )

    def test_waiting_toolbar_and_original_replacement_remain_independent(self):
        view = self.make_surface()
        view.wait()
        self.assertTrue(view.focus_dark)
        view.session.view_mode = view_modes.REPLACE
        self.assertIsNotNone(view.draw_layer(self.bar_size))
        self.assertFalse(view.focus_dark)
        self.native.cutout.assert_not_called()
        view.scroll_lock.watch.assert_called_with(
            view.session.region, self.native.get_hwnd.return_value, view.keys
        )
