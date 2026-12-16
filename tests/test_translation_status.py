"""Offline translation failure handling, retries and preview coalescing."""

import queue
import unittest
from threading import Event
from unittest.mock import Mock, patch

import requests
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.translate.workers import WorkerPool, WorkerResult
from crow_overlay_app.ui import projection as pr
from crow_overlay_app.ui.overlay import OverlayController
from PIL import Image

LINES = (((0, 0, 80, 16), "reading"),)


class WorkerStatusTests(unittest.TestCase):
    def setUp(self):
        self.image = Image.new("RGB", (80, 16), "white")
        self.translator = Mock()
        self.projector = Mock()
        self.pool = WorkerPool(self.projector, self.translator, lambda _: LINES)
        self.pool.start()
        self.addCleanup(self.pool.close)

    def send(self, task_id, engine=tr.AUTO):
        self.pool.submit(task_id, self.image, None, 1, engine)
        self.assertEqual(self.pool.results.get(timeout=2).original, "reading")

    def test_service_failures_are_distinct_and_do_not_expose_exception_details(self):
        for failure, reason, delay in (
            (tr.Unavailable("服务限流，请稍后重试"), "服务限流", 60),
            (tr.Unavailable("额度不足或服务受限"), "额度不足或服务受限", 60),
            (tr.Unavailable("服务返回异常"), "服务返回异常", 6),
            (tr.Unavailable("服务限流", retry_after=3.5), "服务限流", 3.5),
            (requests.Timeout("sensitive"), "连接超时", 6),
            (requests.ConnectionError("sensitive"), "连接失败", 6),
        ):
            with self.subTest(reason=reason):
                self.translator.translate.side_effect = failure
                self.send(1)
                result = self.pool.results.get(timeout=2)
                self.assertEqual((result.note, result.retry_after), (reason, delay))

    def test_layout_failure_does_not_trigger_network_retry(self):
        self.translator.translate.return_value = ("阅读", tr.GOOGLE)
        self.projector.side_effect = ValueError("invalid layout")
        self.send(1)
        result = self.pool.results.get(timeout=2)
        self.assertEqual((result.note, result.retry_after), ("排版失败", 0))

    def test_local_result_bypasses_two_blocked_requests(self):
        entered = [Event(), Event()]
        release = Event()
        self.addCleanup(release.set)

        def block(*args):
            next(event for event in entered if not event.is_set()).set()
            release.wait(5)
            return "迟到", tr.GOOGLE

        self.translator.translate.side_effect = block
        for index in range(2):
            self.send(index)
            self.assertTrue(entered[index].wait(2))
        self.send(2, tr.LOCAL)
        result = self.pool.results.get(timeout=2)
        self.assertEqual((result.task_id, result.text), (2, "reading"))
        self.assertEqual(self.translator.translate.call_count, 2)


class LiveStatusTests(unittest.TestCase):
    def setUp(self):
        app = self.app = OverlayController.__new__(OverlayController)
        app.session = TranslationSession(
            tr.ENHANCED, pr.DUAL, region=(0, 0, 80, 16), phase="run", busy=True, live=True
        )
        self.image = Image.new("RGB", (80, 16), "white")
        app.session.last = self.image.convert("L")
        app.session.cached = (self.image, LINES)
        app.session.original = "reading"
        app._retry_at = 0.0
        app._result_timer = None
        app.root = Mock()
        app.workers = Mock()
        app.workers.results = queue.SimpleQueue()
        app.current_translation = Mock(return_value=True)
        app.grab_source = Mock(return_value=self.image)
        app.adjusting = None
        app.overlay = Mock()
        app.overlay.winfo_ismapped.return_value = True
        app.pane = Mock(progress=False)
        app.card = Mock()
        app.card.winfo_ismapped.return_value = False
        app.buttons = [Mock() for _ in range(4)]
        app.display = Mock()
        app.hide_layer = Mock()
        app.paint = Mock()
        app.on_result = Mock()
        app.bird = Mock()
        app.menu = Mock()
        self.preview = WorkerResult(0, None, None, "翻译中…", "reading", app.session.cached)

    def poll(self, *results):
        for result in results:
            self.app.workers.results.put(result)
        self.app.poll()

    @patch("crow_overlay_app.ui.overlay.time.monotonic")
    def test_live_retry_preserves_the_same_error_until_recovery(self, clock):
        app = self.app
        clock.return_value = 10
        limited = WorkerResult.service_error(0, "服务限流，请稍后重试")
        self.poll(limited)
        self.assertEqual(app.pending_note(), "服务限流  ·  稍后自动重试")
        self.assertEqual(app._retry_at, 70)
        app.display.assert_called_once()
        app.display.reset_mock()
        app.session.compact = True
        clock.return_value = 69
        app.scan(0)
        app.workers.submit.assert_not_called()
        clock.return_value = 70
        app.scan(0)
        app.workers.submit.assert_called_once()
        self.poll(self.preview)
        self.poll(limited)
        app.hide_layer.assert_not_called()
        app.display.assert_not_called()
        app.paint.assert_not_called()
        self.assertEqual(app._retry_at, 130)
        clock.return_value = 131
        app.scan(0)
        self.poll(self.preview, WorkerResult(0, (1, 2, 3), "阅读", ""))
        app.display.assert_called_once()
        self.assertFalse(app._retry_at)
        self.assertEqual(app.session.answer, "阅读")

    def test_view_change_during_retry_cannot_leave_spinner_active(self):
        app = self.app
        failure = WorkerResult.service_error(0, "连接超时")
        self.poll(failure)
        app.display.reset_mock()
        app.session.busy = True
        app.pane.progress = True
        self.poll(self.preview, failure)
        app.display.assert_called_once()
        self.assertFalse(app.session.busy)

    def test_changed_image_can_use_local_terms_immediately(self):
        app = self.app
        self.poll(WorkerResult.service_error(0, "服务限流"))
        app.grab_source.return_value = Image.new("RGB", (80, 16), "black")
        app.scan(0)
        app.workers.submit.assert_called_once()
        self.assertFalse(app._retry_at)

    def test_single_failure_keeps_source_without_automatic_retry(self):
        app = self.app
        app.session.live = False
        self.poll(self.preview, WorkerResult.service_error(0, "连接超时"))
        self.assertEqual(app.pending_note(), "连接超时  ·  可切换引擎")
        self.assertEqual(app.session.cached, self.preview.cached)
        app.display.assert_called_once()
        app.root.after.assert_called_once_with(25, app.poll)
        app.invalidate()
        self.assertFalse(app._retry_at)
