"""Offline tests for translation layout and preferences."""

import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from crow_overlay_app.config import settings, view_modes
from crow_overlay_app.ui.core import theme
from crow_overlay_app.ui.overlay import material, projection as pr


class ProjectionTests(unittest.TestCase):
    @patch.object(settings, "winreg")
    def test_capture_preference_is_opt_in(self, registry):
        registry.QueryValueEx.side_effect = FileNotFoundError
        self.assertFalse(view_modes.capture_enabled())
        registry.QueryValueEx.side_effect = None
        for enabled in (True, False):
            view_modes.save_capture(enabled)
            args = registry.SetValueEx.call_args.args
            self.assertEqual(args[1], "IncludeTranslationInCapture")
            self.assertEqual(args[-1], int(enabled))
            registry.QueryValueEx.return_value = (args[-1], 1)
            self.assertEqual(view_modes.capture_enabled(), enabled)

    def test_translation_only_panel_follows_text(self):
        for color, dark in (("#13151a", True), ("#fefefe", False)):
            im = Image.new("RGB", (386, 55), color)
            panel, actual = material.focus_panel(
                im, "original", "这是译文", (1920, 1000), separate=True
            )
            other, _ = material.focus_panel(
                im, "other text", "这是译文", (1920, 1000), separate=True
            )
            self.assertEqual(panel.tobytes(), other.tobytes())
            self.assertEqual(actual, dark)
            self.assertLess(panel.width, im.width // 2)
            self.assertGreaterEqual(panel.width, theme.font(16).getlength("这是译文") + 30)
            self.assertEqual(panel.height, 38)
            self.assertEqual(panel.getpixel((0, 0)), (255, 0, 254))

    def test_progress_has_stable_size_and_ignores_selection_width(self):
        for color, dark in (("black", True), ("white", False)):
            for width in (80, 420, 1600):
                im = Image.new("RGB", (width, 170), color)
                panel, actual = material.focus_panel(
                    im, "source", "正在翻译…", (1280, 720), separate=True, waiting=True
                )
                self.assertEqual(panel.size, (112, 34))
                self.assertEqual(actual, dark)
                self.assertEqual(panel.size, material.progress_panel(dark, 1).size)
                self.assertNotEqual(panel.tobytes(), material.progress_panel(dark, 1).tobytes())

    def test_long_preview_limits_height_and_signals_card(self):
        im = Image.new("RGB", (1200, 560), "#242629")
        with patch.object(ImageDraw.ImageDraw, "text", autospec=True) as draw:
            panel, _ = material.focus_panel(
                im, "source", "结果行。\\n" * 500, (1024, 600), separate=True
            )
            self.assertLessEqual(panel.width, 540)
            self.assertLessEqual(panel.height, 154)
            self.assertIn("卡片", draw.call_args.args[2])
            self.assertEqual(draw.call_count, 6)

    def test_focus_scales_panels_without_resizing_original_pixels(self):
        im = Image.new("RGB", (300, 80), "#13151a")
        for scale in (1.25, 1.5, 2):
            panel, dark = material.focus_panel(
                im, "source", "这是译文", (1280, 720), separate=True, scale=scale
            )
            self.assertTrue(dark)
            self.assertEqual(panel.height, round(38 * scale))
            self.assertEqual(
                material.progress_panel(dark, scale=scale).size,
                (round(112 * scale), round(34 * scale)),
            )
        self.assertEqual(im.size, (300, 80))

    def test_focus_tracks_ink_bounds_and_wide_text(self):
        im = Image.new("RGB", (820, 180), "#101116")
        boxes = [((92, 32, 612, 72), "Cache hit"), ((100, 80, 306, 115), "OK")]
        bounds = material.text_bounds(im, boxes)
        self.assertEqual(bounds, (92, 32, 612, 115))
        panel, dark = material.focus_panel(im.crop(bounds), "Cache hit\nOK", "已命中\n好的", (900, 600))
        self.assertTrue(dark)
        self.assertGreaterEqual(panel.width, 520 + 40)
        self.assertGreaterEqual(panel.height, 83)
        self.assertEqual(material.text_bounds(im, [((-2, 2, 822, 190), "test")]), (0, 2, 820, 180))

    def test_focus_uses_selected_background_even_on_tight_lines(self):
        for color, dark in (("#17181b", True), ("#fbfaf7", False)):
            im = Image.new("RGB", (98, 20), color)
            panel, actual = material.focus_panel(
                im, "Cache hit", "缓存命中，直接返回用户信息", (800, 600)
            )
            self.assertEqual(actual, dark)
            self.assertGreater(panel.height, im.height)
            self.assertEqual(panel.getpixel((0, 0)), (255, 0, 254))
            self.assertEqual(panel.getpixel((4, 20)), (96, 228, 176) if dark else (0, 133, 101))
            self.assertLessEqual(panel.width, 800)

    def test_focus_falls_back_without_clipping(self):
        im = Image.new("RGB", (320, 40), "white")
        self.assertIsNone(material.focus_panel(im, "x" * 2300, "示例", (800, 600)))
        self.assertIsNone(material.focus_panel(im, "hello", "你好", (96, 100)))

    def test_inline_pages_skip_bilingual_fallback_artwork(self):
        image = Image.new("RGB", (300, 60), "white")
        box = (4, 8, 100, 30)
        with (
            patch.object(material, "interleaved") as dual,
            patch.object(material, "translation_strip") as strip,
        ):
            result = pr.render(image, [(box, "测试")], [(box, "test")])
        self.assertIs(result[0], result[3].image)
        self.assertEqual(result[1:3], (None, None))
        dual.assert_not_called()
        strip.assert_not_called()

    def test_even_ocr_rows_allow_a_fractional_median_height(self):
        image = Image.new("RGB", (300, 60), "white")
        source = [((4, 8, 100, 30), "one"), ((4, 34, 100, 55), "two")]
        blocks = [(box, "测试") for box, _ in source]
        layer, _, _, pages = pr.render(image, blocks, source)
        self.assertEqual(pages.count, 1)
        for box, _ in source:
            self.assertGreater(len(layer.crop(box).getcolors()), 1)

    def test_bilingual_leaves_original_pixels_clear(self):
        for color in ("#202124", "#fff9f1"):
            im = Image.new("RGB", (380, 108), color)
            block = (8, 38, 214, 62)
            ImageDraw.Draw(im).rectangle(block, fill="grey")
            replacement, dual, _ = pr.render(im, [(block, "早上好")])
            self.assertIsNotNone(replacement)
            self.assertIsNotNone(dual)
            self.assertEqual(dual.crop(block).getcolors(), [(206 * 24, (255, 0, 254))])
            self.assertEqual(replacement.getpixel((200, 44)), im.getpixel((0, 0)))
            self.assertEqual(replacement.getpixel((275, 44)), (255, 0, 254))

    def test_dense_lines_use_separate_strip(self):
        im = Image.new("RGB", (350, 70), "white")
        layer, dual, strip = pr.render(
            im, [((5, 5, 180, 25), "第一行"), ((5, 29, 180, 50), "第二行")]
        )
        self.assertIsNone(dual)
        self.assertIsNotNone(strip)
        self.assertIsNotNone(layer)

    def test_long_text_is_not_truncated(self):
        im = Image.new("RGB", (80, 22), "black")
        self.assertEqual(pr.render(im, [((3, 4, 46, 16), "汉字" * 1200)]), (None, None, None))

    @patch.object(settings, "winreg")
    def test_saved_mode(self, registry):
        registry.QueryValueEx.return_value = ("bad value", 1)
        self.assertEqual(view_modes.preferred(), view_modes.REPLACE)
        view_modes.save(view_modes.DUAL)
        registry.QueryValueEx.return_value = (registry.SetValueEx.call_args.args[-1], 1)
        self.assertEqual(view_modes.preferred(), view_modes.DUAL)


if __name__ == "__main__":
    unittest.main()
