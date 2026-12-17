"""Decorated small print, source coordinates and schedule boundaries, entirely offline."""

from unittest import TestCase
from unittest.mock import patch

from crow_overlay_app.ocr import tesseract, translation
from crow_overlay_app.translate import paragraph
from PIL import Image, ImageDraw, ImageOps


def _fixture(mode="RGB", *, color="red", detail=True, gap=6):
    # A two-tone leading icon beside a text-shaped row and a clipped solid control.
    image = Image.new(mode, (208, 61), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((8, 6, 21, 19), fill=color)
    if detail:
        draw.rectangle((8, 13, 21, 19), fill="#555555")
    for x in range(22 + gap, 185, 12):
        draw.rectangle((x, 8, x + 7, 18), fill="black")
    draw.rectangle((12, 54, 122, 60), fill="navy")
    return image


def _layout(image):
    gray = ImageOps.autocontrast(image.convert("L"))
    translation._prepare_layout(gray, image)
    return gray


class WorkshopTests(TestCase):
    def test_colour_detail_and_edge_strip_mask_only_the_ocr_copy(self):
        for mode in ("RGB", "RGBA"):
            for scale in (1, 2):
                image = _fixture(mode)
                image = image.resize((208 * scale, 61 * scale), Image.Resampling.NEAREST)
                before = image.tobytes()
                with self.subTest(mode=mode, scale=scale):
                    gray = _layout(image)
                    self.assertEqual(
                        gray.crop((0, 0, 25 * scale, 21 * scale)).getextrema(),
                        (255, 255),
                    )
                    self.assertEqual(gray.getpixel((30 * scale, 12 * scale)), 0)
                    self.assertEqual(gray.getpixel((40 * scale, 58 * scale)), 255)
                    self.assertEqual(image.tobytes(), before)

    def test_keep_letters_adjacent_marks_and_non_solid_edge_text(self):
        for case in ({"color": "black"}, {"detail": False}, {"gap": 2}):
            image = _fixture(**case)
            ImageDraw.Draw(image).rectangle((50, 54, 83, 60), fill="white")
            with self.subTest(**case):
                gray = _layout(image)
                self.assertLess(gray.getpixel((12, 7)), 155)
                self.assertLess(gray.getpixel((16, 56)), 155)

    def test_technology_compounds_only_and_no_second_pass(self):
        line = "Al-powered Al-Generated Al-Jazeera Al Al-based my_Al-ready /Al-assisted"
        expected = "AI-powered AI-Generated Al-Jazeera Al Al-based my_Al-ready /Al-assisted"
        tsv = f"5\t1\t1\t1\t1\t1\t88\t28\t216\t24\t93\t{line}"
        with patch.object(tesseract, "recognize_tsv", return_value=tsv) as recognize:
            self.assertEqual(translation.read(_fixture()), [((30, 5, 120, 15), expected)])
            recognize.assert_called_once()

    def test_tight_schedule_stays_separate_in_both_directions(self):
        for divider in ("|", "·"):
            when = f"21 Apr 2028 {divider} 9:30 - 10:00 {divider} Main Conference Hall"
            lines = [
                ((0, 0, 264, 12), "Learn to build an application"),
                ((0, 16, 264, 28), when),
                ((0, 32, 264, 44), "Bring a notebook to the session."),
            ]
            self.assertEqual(paragraph.paragraphs(lines), lines)
            self.assertEqual(paragraph.translate(lines, lambda text: text), lines)

    def test_time_in_ordinary_wrapped_prose_still_joins(self):
        lines = [
            ((0, 4, 297, 17), "The event starts at 9:30 and"),
            ((0, 20, 201, 33), "continues until noon."),
        ]
        self.assertEqual(len(paragraph.paragraphs(lines)), 1)
