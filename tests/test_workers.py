"""Deterministic worker tests. No desktop, DLL, or live translation service."""

import unittest
from dataclasses import FrozenInstanceError
from queue import Empty
from threading import Event
from unittest.mock import Mock

from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate.workers import WorkerPool
from PIL import Image


def lines(text):
    return [((0, 0, 80, 16), text)]


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.image = Image.new("RGB", (80, 16), "white")
        self.read = Mock(return_value=lines("hello"))
        self.translator = Mock()
        self.translator.translate.return_value = ("你好", tr.GOOGLE)
        self.projector = Mock(return_value=("one", "two", "three"))
        self.pool = WorkerPool(self.projector, self.translator, self.read)
        self.pool.start()
        self.addCleanup(self.pool.close)

    def take(self):
        return self.pool.results.get(timeout=2)

    def block_request(self):
        entered, release, finished = Event(), Event(), Event()
        self.addCleanup(release.set)

        def convert(text, source, target, engine, active):
            if text == "old":
                entered.set()
                release.wait(4)
                finished.set()
                raise tr.Unavailable("过期错误")
            return "新的译文", tr.GOOGLE

        self.translator.translate.side_effect = convert
        self.pool.submit(1, self.image, lines("old"), 1, tr.AUTO)
        self.assertIsNone(self.take().text)
        self.assertTrue(entered.wait(2))
        return self.translator.translate.call_args.args[-1], release, finished

    def test_replacement_does_not_wait_for_stale_http(self):
        active, release, finished = self.block_request()
        self.pool.submit(2, self.image, None, 1, tr.AUTO)
        self.assertFalse(active())
        self.assertEqual(self.take().original, "hello")
        result = self.take()
        self.assertEqual(
            (result.task_id, result.text, result.providers), (2, "新的译文", (tr.GOOGLE,))
        )
        release.set()
        self.assertTrue(finished.wait(2))
        with self.assertRaises(Empty):
            self.pool.results.get(timeout=0.1)

    def test_cancel_and_close_ignore_late_failure(self):
        active, release, finished = self.block_request()
        self.pool.cancel()
        self.assertFalse(active())
        self.pool.close()
        release.set()
        self.assertTrue(finished.wait(2))
        with self.assertRaises(Empty):
            self.pool.results.get(timeout=0.1)
        with self.assertRaises(RuntimeError):
            self.pool.submit(2, self.image, None, 1, tr.AUTO)

    def test_ocr_cache_and_retranslation_with_new_direction(self):
        for task_id in (1, 2):
            self.pool.submit(task_id, self.image.copy(), None, 1, tr.AUTO)
            preview = self.take()
            self.assertEqual(preview.original, "hello")
            self.assertEqual(self.take().text, "你好")
        self.read.assert_called_once()
        with self.assertRaises(FrozenInstanceError):
            preview.task_id = 999
        self.pool.submit(3, *preview.cached, 2, tr.GOOGLE)
        self.take()
        self.take()
        self.read.assert_called_once()
        self.assertEqual(self.translator.translate.call_args.args[1:4], ("zh-CN", "en", tr.GOOGLE))
        self.image.putpixel((1, 1), (0, 0, 0))
        self.pool.submit(4, self.image, None, 1, tr.AUTO)
        self.take()
        self.take()
        self.assertEqual(self.read.call_count, 2)

    def test_local_is_snapshot_without_network_or_projection(self):
        supplied = lines("offline")
        self.pool.submit(1, self.image, supplied, 0, tr.OCR_ONLY)
        supplied.clear()
        self.assertEqual(self.take().original, "offline")
        result = self.take()
        self.assertEqual((result.text, result.layers), ("offline", (None, None, None)))
        self.translator.translate.assert_not_called()
        self.projector.assert_not_called()
        self.read.assert_not_called()

    def test_canceled_ocr_never_sends_text(self):
        entered, release = Event(), Event()
        self.addCleanup(release.set)

        def read(_image):
            entered.set()
            release.wait(4)
            return lines("discarded")

        self.read.side_effect = read
        self.pool.submit(1, self.image, None, 1, tr.AUTO)
        self.assertTrue(entered.wait(2))
        self.pool.cancel()
        self.pool.submit(1, self.image, lines("replacement"), 1, tr.OCR_ONLY)
        release.set()
        self.assertEqual(self.take().original, "replacement")
        self.assertEqual(self.take().text, "replacement")
        self.translator.translate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
