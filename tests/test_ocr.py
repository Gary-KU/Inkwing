"""Offline coverage for the shared native runtime and both layout policies."""

import ctypes
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from crow_overlay_app.ocr import code, tesseract, translation
from crow_overlay_app.ocr.tesseract import Segmentation
from PIL import Image, ImageDraw, ImageFont


def word(text, confidence=96, x=16, y=16, line=1):
    return f"5\t1\t1\t1\t{line}\t1\t{x}\t{y}\t24\t24\t{confidence}\t{text}"


class RuntimeTests(unittest.TestCase):
    def test_search_paths(self):
        root = Path("C:/test-app")
        with patch.object(sys, "frozen", True, create=True):
            self.assertEqual(tesseract.runtime_directory(), Path(sys.executable).parent / "runtime")
        with patch.object(tesseract, "ROOT", root), patch.object(Path, "is_file") as exists:
            exists.return_value = True
            self.assertEqual(tesseract.runtime_directory(), root)
            exists.return_value = False
            self.assertEqual(
                tesseract.runtime_directory(),
                Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Crow Translate" / "bin",
            )

    def test_lazy_load_and_shared_idle_expiry(self):
        with (
            patch.object(tesseract, "_Native") as native,
            patch.object(tesseract, "atexit"),
            patch.object(tesseract.threading, "Timer") as timer,
        ):
            runtime = tesseract._Runtime()
            native.assert_not_called()
            timer.assert_not_called()
            with patch.object(tesseract, "_runtime", runtime):
                self.assertTrue(code.prewarm())
                translation.prepare()
                native.assert_called_once()
                timer.assert_called_once()
                with (
                    patch.object(
                        tesseract.threading, "current_thread", return_value=timer.return_value
                    ),
                    patch.object(tesseract.time, "monotonic", return_value=runtime._deadline + 1),
                ):
                    timer.return_value.start.assert_called_once()
                    runtime._expire()
                native.return_value.close.assert_called_once()
                translation.prepare()
                self.assertEqual(timer.call_count, 2)
                tesseract.shutdown()
                self.assertFalse(code.prewarm())
                self.assertIsNone(runtime._timer)

    def test_failed_prewarm_closes_partial_api_and_retries(self):
        with (
            patch.object(tesseract, "_Native") as factory,
            patch.object(tesseract, "_runtime", tesseract._Runtime()),
            patch.object(tesseract, "atexit"),
            patch.object(tesseract.threading, "Timer"),
        ):
            factory.return_value.start.side_effect = [RuntimeError(), None]
            self.assertFalse(code.prewarm())
            factory.return_value.close.assert_called_once()
            self.assertTrue(code.prewarm())
            tesseract.shutdown()

    def test_clear_after_each_frame_including_null_result(self):
        native = tesseract._Native.__new__(tesseract._Native)
        native.api = 123
        native.segment = Mock()
        native.set_image = Mock()
        native.clear = Mock()
        native.clear_adaptive = Mock()
        native.free_text = Mock()
        data = ctypes.create_string_buffer(b"result")
        native.get_tsv = Mock(side_effect=[ctypes.addressof(data), None])
        image = Image.new("L", (10, 10))
        self.assertEqual(native.read(image, Segmentation.LINE), "result")
        self.assertIsNone(native.read(image, Segmentation.BLOCK))
        self.assertEqual(native.segment.call_args_list, [call(123, 7), call(123, 6)])
        native.free_text.assert_called_once_with(ctypes.addressof(data))
        self.assertEqual(native.clear.call_count, 2)
        self.assertEqual(native.clear_adaptive.call_count, 2)


class LayoutTests(unittest.TestCase):
    def test_tsv_policies(self):
        tsv = "\n".join((word("中"), word("文", x=40), word("}", 5, y=60, line=2)))
        with patch.object(tesseract, "recognize_tsv", return_value=tsv):
            gray = Image.new("L", (80, 60), 255)
            lines, confidence = translation._attempt(gray, 2.4, Segmentation.BLOCK)
            self.assertEqual(lines, [((0, 0, 20, 10), "中文")])
            self.assertEqual(confidence, 96)
            text, boxes = code.recognize_layout(gray)
            self.assertIn("}", text)
            self.assertEqual(boxes[1], (0, 0, 28, 14))

    def test_translation_retries_only_low_confidence(self):
        image = Image.new("L", (180, 40), 255)
        ImageDraw.Draw(image).rectangle((8, 10, 160, 20), fill=0)
        with patch.object(
            tesseract, "recognize_tsv", side_effect=[word("bad", 50), word("ok")]
        ) as read:
            result = translation.read(image)
            self.assertEqual(result[0][1], "ok")
            self.assertEqual(
                [args.args[1] for args in read.call_args_list],
                [Segmentation.LINE, Segmentation.BLOCK],
            )
        with patch.object(tesseract, "recognize_tsv", return_value=word("ok")) as read:
            translation.read(image)
            read.assert_called_once()

    def test_installed_language_models(self):
        folder = tesseract.runtime_directory()
        if not (folder / tesseract.DLL_NAME).is_file():
            self.skipTest("Crow Translate runtime unavailable")
        cases = [("Good morning", "arial.ttf"), ("Hello world", "arial.ttf")]
        if (folder / "tessdata" / "chi_sim.traineddata").is_file():
            cases.append(("中英文混合", "msyh.ttc"))
        translation.prepare()
        for message, font in cases:
            with self.subTest(message=message):
                image = Image.new("RGB", (340, 80), "white")
                draw = ImageDraw.Draw(image)
                draw.text((16, 8), message, font=ImageFont.truetype(font, 40), fill="black")
                self.assertEqual([text for _, text in translation.read(image)], [message])
                self.assertTrue(code.prewarm())


if __name__ == "__main__":
    unittest.main()
