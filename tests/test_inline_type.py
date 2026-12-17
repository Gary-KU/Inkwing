"""Pixel-level checks for an identifier prefix selected next to unselected code."""

import unittest
from unittest.mock import patch

from crow_overlay_app.ui.overlay import projection as pr
from PIL import Image, ImageChops, ImageDraw


class InlineTypeTests(unittest.TestCase):
    def sample(self, separator="-"):
        image = Image.new("RGB", (73, 24), "#1e1e1e")
        draw = ImageDraw.Draw(image)
        draw.rectangle((10, 0, 39, 1), fill="#669955")
        for x in range(2, 63, 8):
            draw.rectangle((x, 10, x + 4, 16), outline="#d4d4d4")
        if separator:
            y = 13 if separator == "-" else 19
            draw.line((65, y, 69, y), fill="#d4d4d4")
        draw.line((72, 11, 72, 15), fill="#d4d4d4")
        return image

    def test_tall_ocr_box_keeps_letter_height_separator_and_neighbor(self):
        for separator in ("-", "_"):
            with self.subTest(separator=separator):
                image = self.sample(separator)
                box = (2, 0, 71, 22)
                layer = pr.render(
                    image,
                    [(box, "恒定 " + separator)],
                    [(box, "constant" + separator)],
                )[0]
                key = Image.new("RGB", image.size, pr.TRANSPARENT_KEY)
                changed = ImageChops.difference(key, layer)
                left, top, right, bottom = changed.getbbox()
                self.assertEqual(left, 2)
                self.assertLessEqual(bottom - top, 12)
                self.assertIsNone(changed.crop((64, 0, 73, 24)).getbbox())
                self.assertIsNone(changed.crop((0, 0, 73, 2)).getbbox())
                self.assertLessEqual(65 - right, 4)
                self.assertEqual(layer.getpixel((2, 10)), (30, 30, 30))

    def test_missing_separator_or_ordinary_prose_uses_regular_layout(self):
        rect = (0, 0, 73, 24)
        layer = Image.new("RGB", (73, 24), pr.TRANSPARENT_KEY)
        self.assertFalse(pr._identifier_prefix(layer, self.sample(""), rect, "constant-", "恒定-"))
        self.assertFalse(pr._identifier_prefix(layer, self.sample(), rect, "constant", "恒定"))
        with patch.object(pr, "_identifier_prefix") as special:
            blocks = [(rect, "恒定-"), (rect, "其他内容")]
            pr.render(self.sample(), blocks, [(rect, "constant-"), (rect, "Other")])
            special.assert_not_called()
