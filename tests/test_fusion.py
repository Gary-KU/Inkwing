"""Offline synthetic tests for in-place translation. No screenshots or services."""

import unittest

from crow_overlay_app.ui.overlay import projection as pr
from crow_overlay_app.ui.core import theme
from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageStat


class FusionTests(unittest.TestCase):
    def setUp(self):
        self.font = theme.font(19, face="arial.ttf")

    def sample(self, im, color, text="Original source text", y=8):
        draw = ImageDraw.Draw(im)
        draw.text((10, y), text, color, font=self.font)
        return draw.textbbox((10, y), text, font=self.font)

    def merge(self, im, layer):
        self.assertIsNotNone(layer)
        mask = pr._distance(layer, Image.new("RGB", im.size, theme.TRANSPARENT_KEY))
        return Image.composite(layer, im, mask.point([0] + [255] * 255))

    def test_flat_background_keeps_color_and_transparent_whitespace(self):
        for bg, ink in (
            ("white", "#cc542d"),
            ("#17181a", "#ffa848"),
            ("white", "#2b865e"),
            ("white", "#616161"),
            ("white", "#b6413c"),
        ):
            with self.subTest(ink=ink):
                im = Image.new("RGB", (400, 50), bg)
                rect = self.sample(im, ink)
                layer, _, _ = pr.render(im, [(rect, "中文译文")])
                result = self.merge(im, layer)
                expected = Image.new("RGB", (1, 1), ink).getpixel((0, 0))
                self.assertGreater(
                    dict((rgb, n) for n, rgb in result.getcolors(5000)).get(expected, 0), 20
                )
                self.assertEqual(layer.getpixel((40, rect[1] - 1)), (255, 0, 254))

    def test_weight_follows_source_strokes(self):
        for file, bold in (("segoeui.ttf", False), ("segoeuib.ttf", True)):
            font = theme.font(18, face=file)
            delta = Image.new("L", (330, 30))
            ImageDraw.Draw(delta).text((5, 2), "Build failed: File not found", 255, font=font)
            self.assertEqual(pr._uses_bold(delta), bold)

    def test_diagonal_gradient_erases_original_strokes_only(self):
        ramp = Image.linear_gradient("L")
        base = ImageOps.colorize(
            Image.blend(ramp, ramp.rotate(90), 0.5), "#bbcde8", "#ffffff"
        ).resize((365, 55))
        im = base.copy()
        rect = self.sample(im, "#413625", "A long sentence for testing")
        layer, _, _ = pr.render(im, [(rect, "短句")])
        result = self.merge(im, layer)
        # To the right of the new text, only the original background should remain.
        diff = ImageChops.difference(result, base).crop((70, rect[1], rect[2], rect[3]))
        self.assertLess(max(ImageStat.Stat(diff).mean), 0.4)
        self.assertLessEqual(max(v for _, v in diff.getextrema()), 3)

    def test_do_not_erase_unrecognized_button(self):
        im = Image.new("RGB", (370, 50), "#ffffff")
        rect = self.sample(im, "#123456", "Save")
        x = rect[2] + 8
        ImageDraw.Draw(im).rectangle((x, 6, x + 100, 36), fill="#f6f8fa")
        replacement, _, strip = pr.render(im, [(rect, "保存所有文件")])
        self.assertIsNone(replacement)
        self.assertIsNotNone(strip)
        layer, _, _ = pr.render(im, [(rect, "保存")])
        self.assertIsNotNone(layer)
        self.assertEqual(layer.crop((x, 6, x + 100, 36)).getcolors(), [(3000, (255, 0, 254))])

    def test_textured_background_uses_fallback(self):
        im = Image.new("RGB", (400, 50), "#ffffff")
        draw = ImageDraw.Draw(im)
        for x in range(0, 400, 4):
            draw.line((x, 0, x, 49), fill="#9c9475")
        rect = self.sample(im, "#173722")
        layer, _, strip = pr.render(im, [(rect, "中文译文")])
        self.assertIsNone(layer)
        self.assertIsNotNone(strip)

    def test_consistent_line_rhythm_and_font(self):
        im = Image.new("RGB", (390, 128), "white")
        blocks = [(self.sample(im, "#181818", y=y), "中文译文") for y in (4, 42, 80)]
        result = self.merge(im, pr.render(im, blocks)[0])
        pieces = [result.crop((0, y, 300, y + 35)).tobytes() for y in (4, 42, 80)]
        self.assertEqual(len(set(pieces)), 1)


if __name__ == "__main__":
    unittest.main()
