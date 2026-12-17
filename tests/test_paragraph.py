"""Dense print, line merging and in-place pagination without external services."""

from unittest import TestCase
from unittest.mock import Mock

from crow_overlay_app.translate import paragraph
from crow_overlay_app.ui.overlay import projection as pr
from crow_overlay_app.ui.core import theme
from PIL import Image, ImageChops, ImageDraw


def sample():
    lines = []
    for i in range(19):
        y = 5 + 13 * i
        # Deliberate overlap: small print can have inaccurate OCR ascenders.
        box = (6, y, 326 if i < 18 else 85, y + (19 if i == 7 else 11))
        lines.append(
            (box, "The text is wrapped across the narrow page column" if i < 18 else "at noon.")
        )
    return lines


class ParagraphTests(TestCase):
    def test_one_call_for_nineteen_lines(self):
        convert = Mock(return_value="这是译文。")
        blocks = paragraph.translate(sample(), convert)
        convert.assert_called_once()
        request = convert.call_args.args[0]
        self.assertLess(len(request.encode("utf8")), 1480)
        self.assertNotIn("\n", request)
        self.assertIn("column at noon.", request)
        self.assertEqual(blocks, [((6, 5, 326, 250), "这是译文。")])

    def test_keep_columns_and_independent_labels_separate(self):
        group = sample()[:4]
        right = [((x + 350, y, r + 350, b), s) for (x, y, r, b), s in group]
        self.assertEqual(len(paragraph.paragraphs(group + right)), 2)
        labels = [((2, i * 13, 220, i * 13 + 11), f"[INFO] Opened file {i}") for i in range(12)]
        convert = Mock(return_value="服务合并的译文")
        out = paragraph.translate(labels, convert)
        convert.assert_called_once()
        self.assertEqual(len(convert.call_args.args[0].splitlines()), 12)
        self.assertEqual(out, [(paragraph.bounds(labels), "服务合并的译文")])

    def test_batch_limit_uses_bytes(self):
        labels = [((12, 22 * i, 120, 22 * i + 12), "文档" + str(i)) for i in range(20)]
        convert = Mock(side_effect=lambda s: s)
        self.assertEqual(paragraph.translate(labels, convert, 40), labels)
        self.assertTrue(all(len(c.args[0].encode()) <= 40 for c in convert.call_args_list))

    def test_short_breaks_and_hyphenated_compound(self):
        lines = [
            ((3, 1, 288, 13), "The robot used a wheel-"),
            ((3, 14, 288, 26), "legged design in the exper-"),
            ((3, 27, 175, 39), "iment yesterday."),
        ]
        self.assertEqual(
            paragraph.paragraphs(lines)[0][1],
            "The robot used a wheel-legged design in the experiment yesterday.",
        )

    def test_dense_paper_never_needs_a_card(self):
        im = Image.new("RGB", (348, 256), "white")
        draw = ImageDraw.Draw(im)
        for box, _ in sample():
            draw.line((box[0], box[1] + 4, box[2], box[1] + 4), fill="black")
        draw.rectangle((332, 0, 347, 255), fill="#315877")
        text = "今天天气很好，适合去公园散步。" * 21
        for value, expected in ((text, 1), (text * 3, 3)):
            with self.subTest(chars=len(value)):
                out = paragraph.translate(sample(), lambda s: value)
                layer, _, _, pages = pr.render(im, out, source=sample())
                self.assertEqual(layer.size, im.size)
                self.assertEqual(pages.count, expected)
                self.assertEqual(
                    layer.crop((332, 0, 348, 256)).getcolors(), [(4096, (255, 0, 254))]
                )
                self.assertFalse(pages.turn(-1))
                if pages.count > 1:
                    original = layer.copy()
                    self.assertEqual("".join(pages.overflow[0][2].lines), value)
                    self.assertTrue(pages.turn(1))
                    self.assertTrue(pages.turn(-1))
                    self.assertIsNone(ImageChops.difference(original, layer).getbbox())

    def test_short_labels_still_keep_native_colors(self):
        im = Image.new("RGB", (340, 50), "#181818")
        ImageDraw.Draw(im).text((14, 8), "Example warning", "#ef9801", font=theme.font(16))
        source = [((13, 8, 181, 29), "Example warning")]
        layer, _, _, pages = pr.render(im, [((13, 8, 181, 29), "样例警告")], source=source)
        self.assertEqual(pages.count, 1)
        self.assertTrue(
            any(r > 215 and 100 < g < 180 and b < 30 for _, (r, g, b) in layer.getcolors(4096))
        )
