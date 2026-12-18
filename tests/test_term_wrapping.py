"""Regression coverage for mixed-script capture layout, without screenshots or OCR."""

from math import ceil
from unittest import TestCase

from PIL import Image, ImageChops

from inkwing.ui.core import theme
from inkwing.ui.overlay import material, projection


class TermWrappingTests(TestCase):
    def test_terms_move_intact_to_next_line_at_different_scales(self):
        terms = (
            "19/60", "19 / 60", "28%", "75.25％", "2 GHz", "1.5 MB/s", "1,024.5",
            "98217", "V4.1", "CPU/GPU", "Inkwing", "Microsoft Copilot", "InnoCentre KLT",
        )
        for size in (12, 18, 32):
            font = theme.font(size, locale="zh")
            for term in terms:
                text = f"选取{term}数据"
                width = ceil(font.getlength(f"选取{term}")) - 1
                for wrap in (projection._prose_lines, material._wrap):
                    with self.subTest(term=term, size=size):
                        lines = list(wrap(text, font, width))
                        self.assertEqual("".join(lines), text)
                        self.assertTrue(any(term in line for line in lines), lines)
                        self.assertTrue(all(font.getlength(line) <= width for line in lines))

    def test_punctuation_does_not_strand_a_token(self):
        font = theme.font(18, locale="zh")
        text = "当前数值（19/60），占比28%。待处理。"
        for width in range(125, 260):
            lines = list(projection._prose_lines(text, font, width))
            self.assertEqual("".join(lines), text)
            self.assertFalse(any(line.startswith(("）", "，", "。")) for line in lines), lines)
            self.assertFalse(any(line.endswith("（") for line in lines), lines)
            for term in ("19/60", "28%"):
                self.assertTrue(any(term in line for line in lines), lines)

    def test_brackets_must_not_force_an_exact_fit_fraction_apart(self):
        font = theme.font(18, locale="zh")
        width = ceil(font.getlength("19/60"))
        self.assertIn("19/60", list(material._wrap("（19/60）", font, width)))

    def test_name_too_wide_breaks_between_words_first(self):
        font = theme.font(18, locale="zh")
        width = ceil(font.getlength("Microsoft C"))
        lines = list(material._wrap("Microsoft Copilot\n独立行", font, width))
        self.assertEqual(lines, ["Microsoft", "Copilot", "独立行"])

    def test_narrow_capture_advances_and_does_not_paint_adjacent_pixels(self):
        text = "甲V4.1乙19/60"
        font, step, rows, lines = projection._layout_prose(text, 3, 4, 18)
        self.assertEqual("".join(lines), text)
        self.assertEqual(rows, 1)
        spec = projection.PageSpec((7, 7, 10, 11), "black", font, step, rows, lines)
        base = Image.new("RGB", (20, 20), "white")
        for page in range(len(lines)):
            image = base.copy()
            projection._write_page(image, spec, page)
            changed = ImageChops.difference(base, image)
            self.assertIsNotNone(changed.getbbox())
            changed.paste("black", spec.bounds)
            self.assertIsNone(changed.getbbox())

    def test_inline_pagination_preserves_terms_and_restores_first_page(self):
        value = "验证19/60项，版本V4.1，增幅28%。" * 6
        bounds = (3, 2, 107, 44)
        image = Image.new("RGB", (110, 46), "white")
        pages = projection.InlinePages(image, [(bounds, value)], [(bounds, "Example")])
        self.assertGreater(pages.count, 1)
        lines = pages.overflow[0][2].lines
        self.assertEqual("".join(lines), value)
        for term in ("19/60", "V4.1", "28%"):
            self.assertEqual(sum(line.count(term) for line in lines), value.count(term))
        original = pages.image.copy()
        self.assertTrue(pages.turn(1))
        self.assertTrue(pages.turn(-1))
        self.assertIsNone(ImageChops.difference(original, pages.image).getbbox())
