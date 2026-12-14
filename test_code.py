"""Offline smoke tests. Run on Windows x64 with py -3.12 -B test_code.py."""
import json
from pathlib import Path
import runpy
import threading
import unittest

from PIL import Image, ImageDraw, ImageFont

from crow_code_engine import _parse, explain, validate_service
from crow_code_ocr import recognize_layout
from crow_inline import render, changed

reader = runpy.run_path(str(Path(__file__).with_name("crow_code.pyw")))


class CodeTests(unittest.TestCase):
    def test_source_is_preserved(self):
        source = "def f(a):\n\treturn a + 1\n\n"
        raw = dict(language="Python", summary="返回后继值", comments=[
            dict(line=2, text="计算\n下一个值"), dict(line=99, text="越界"),
            dict(line=3, text="空白"), dict(line=2, text="重复")])
        notes = _parse(json.dumps(raw), source.split("\n"))
        text, rows = reader["annotate"](source, notes)
        self.assertEqual(rows, [1, None, 2, 3, 4])
        self.assertEqual("\n".join(line for line, n in zip(text.split("\n"), rows) if n), source)
        self.assertIn("\t# 计算 下一个值", text)

    def test_service(self):
        validate_service(("http://localhost:11434/v1/chat/completions", "local", ""))
        with self.assertRaises(ValueError):
            validate_service(("http://example.com/v1/chat/completions", "model", ""))
        event = threading.Event()
        event.set()
        with self.assertRaises(InterruptedError):
            explain("hello", event)

    def test_inline(self):
        gray = Image.new("L", (600, 70), 32)
        boxes = {1: (8, 12, 200, 30)}
        layer, count = render(gray, boxes, {1: "示例"}, "// ", .80)
        self.assertEqual(count, 1)
        self.assertGreater(layer.getbbox()[0], 200)
        self.assertLessEqual(layer.getextrema()[3][1], 204)
        after = gray.copy()
        ImageDraw.Draw(after).rectangle((232, 10, 246, 40), fill=245)
        self.assertTrue(changed(gray, after))
        self.assertFalse(changed(gray, gray))
        self.assertEqual(render(after, boxes, {1: "示例"}, "// ", .90)[1], 0)

    def test_ocr(self):
        source = "def double(value):\n    return value * 2"
        image = Image.new("RGB", (522, 130), "#151825")
        ImageDraw.Draw(image).multiline_text((15, 12), source, fill="white",
                                             font=ImageFont.truetype("consola.ttf", 24), spacing=8)
        text, boxes = recognize_layout(image)
        self.assertEqual(text, source)
        self.assertGreater(boxes[2][0], boxes[1][0])
        self.assertGreater(boxes[2][1], boxes[1][3])


if __name__ == "__main__":
    unittest.main()
