"""Offline checks for the conservative small-print OCR pass."""

import unittest
from unittest.mock import patch

from crow_overlay_app.ocr import tesseract, translation
from crow_overlay_app.ocr.tesseract import Segmentation
from PIL import Image, ImageDraw, ImageFont, ImageOps


def page(count=8, *, gutter=4, irregular=False, indent=0, height=10):
    """Regular rows with known boundaries, independent of the installed fonts."""
    width = 8 * 34 + 7 * gutter
    canvas = Image.new("L", (width + 64, 16 * count + 32), 255)
    draw = ImageDraw.Draw(canvas)
    lines = []
    for index in range(count):
        left = 10 + (indent if index == 3 else 0)
        top = 8 + index * 16 + (9 if irregular and index > 2 else 0)
        for word in range(8):
            x = left + word * (34 + gutter)
            draw.rectangle((x, top, x + 33, top + height - 1), fill=0)
        bounds = left, top, left + width, top + height
        lines.append((bounds, "Each line has at least eight words here."))
    return canvas, lines


class DenseOcrTests(unittest.TestCase):
    def test_regular_prose_preserves_original_segmentation_and_coordinates(self):
        for count, mode in ((8, Segmentation.BLOCK), (16, Segmentation.AUTO)):
            image, lines = page(count)
            for crop in (image, ImageOps.invert(image)):
                with (
                    self.subTest(count=count),
                    patch.object(translation, "_attempt", return_value=(lines, 95)) as attempt,
                ):
                    self.assertEqual(translation.read(crop), lines)
                    attempt.assert_called_once()
                    self.assertEqual(attempt.call_args.args[1:], (2.4, mode))

    def test_short_sparse_mixed_and_multi_column_crops_keep_full_scale(self):
        for changes in (
            {"count": 1},
            {"count": 5},
            {"gutter": 1},
            {"gutter": 22},
            {"height": 7},
            {"irregular": True},
            {"indent": 24},
        ):
            image, lines = page(**changes)
            with (
                self.subTest(**changes),
                patch.object(translation, "_attempt", return_value=(lines, 96)) as attempt,
            ):
                translation.read(image)
                attempt.assert_called_once()
                self.assertEqual(attempt.call_args.args[1], 3.6)

    def test_two_regular_columns_do_not_qualify(self):
        column, lines = page()
        spread = Image.new("L", (2 * column.width, column.height), 255)
        spread.paste(column, (0, 0))
        spread.paste(column, (column.width, 0))
        with patch.object(translation, "_attempt", return_value=(lines, 96)) as attempt:
            translation.read(spread)
        attempt.assert_called_once()
        self.assertEqual(attempt.call_args.args[1], 3.6)

    def test_partial_or_mixed_results_never_outrank_full_scale(self):
        image, lines = page()
        (left, top, right, bottom), text = lines[0]
        clipped = [((left + 40, top, right, bottom), text), *lines[1:]]
        mixed = [(lines[0][0], "Use 本地模式 for the files in this folder."), *lines[1:]]
        missing = [(lines[0][0], "Each line has eight words here."), *lines[1:]]
        for reason, first, score in (
            ("low confidence", lines, 85),
            ("empty", [], 0),
            ("missing row", lines[:-1], 99),
            ("reordered", lines[::-1], 99),
            ("clipped", clipped, 99),
            ("missing words", missing, 99),
            ("mixed", mixed, 99),
        ):
            with (
                self.subTest(reason=reason),
                patch.object(
                    translation, "_attempt", side_effect=[(first, score), (lines, 88)]
                ) as attempt,
            ):
                self.assertIs(translation.read(image), lines)
                self.assertEqual([call.args[1] for call in attempt.call_args_list], [2.4, 3.6])

    def test_original_low_confidence_alternate_is_still_available(self):
        image, lines = page()
        with patch.object(
            translation, "_attempt", side_effect=[([], 0), (lines[:-1], 52), (lines, 95)]
        ) as attempt:
            self.assertIs(translation.read(image), lines)
            self.assertEqual(attempt.call_args.args[1:], (2.4, Segmentation.SPARSE))

    def test_native_small_print(self):
        folder = tesseract.runtime_directory()
        if not (folder / tesseract.DLL_NAME).is_file():
            self.skipTest("Crow Translate runtime unavailable")
        message = "The new system collects information and checks each result."
        font = ImageFont.truetype("arial.ttf", 11)
        image = Image.new("RGB", (round(font.getlength(message)) + 24, 160), "white")
        draw = ImageDraw.Draw(image)
        for index in range(8):
            draw.text((12, 8 + index * 16), message, fill="black", font=font)
        with patch.object(translation, "_attempt", wraps=translation._attempt) as attempt:
            lines = translation.read(image)
        self.assertEqual([text for _, text in lines], [message] * 8)
        self.assertEqual([call.args[1] for call in attempt.call_args_list], [2.4])
        for index, ((left, top, right, bottom), _) in enumerate(lines):
            self.assertLessEqual(abs(left - 12), 2)
            self.assertLessEqual(abs(right - image.width + 12), 2)
            self.assertLessEqual(abs((top + bottom) / 2 - (15 + index * 16)), 2)
