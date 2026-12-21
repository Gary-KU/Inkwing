"""Offline translation failure handling, retries and preview coalescing."""

import queue
import unittest
from threading import Event
from unittest.mock import Mock, patch

import requests
from inkwing.config import view_modes
from inkwing.config import language
from inkwing.translate import engine as tr
from inkwing.translate.session import TranslationSession
from inkwing.translate.workers import WorkerPool, WorkerResult
from inkwing.ui.overlay.card import ResultCardView
from inkwing.ui.overlay.flow import FlowOutput, TranslationFlow
from inkwing.ui.overlay.surface import OverlaySurface
from inkwing.ui.overlay.toolbar import ToolbarView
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
        self.send(2, tr.OCR_ONLY)
        result = self.pool.results.get(timeout=2)
        self.assertEqual((result.task_id, result.text), (2, "reading"))
        self.assertEqual(self.translator.translate.call_count, 2)


class LiveStatusTests(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(patch.object(language, "_current", "zh"))
        image = Image.new("RGB", (80, 16), "white")
        session = TranslationSession(
            tr.AUTO, view_modes.DUAL, region=(0, 0, 80, 16), phase="run", busy=True, live=True,
            last=image.convert("L"), cached=(image, LINES), original="reading",
        )
        workers = Mock(spec=WorkerPool)
        workers.results = queue.SimpleQueue()
        surface = Mock(spec=OverlaySurface, resizing=False, progress=False)
        surface.grab_source.return_value = image
        surface.visible.return_value = True
        card = Mock(spec=ResultCardView)
        card.visible.return_value = False
        self.actions = Mock(spec=FlowOutput)
        self.actions.current_translation.return_value = True
        self.flow = TranslationFlow(
            Mock(), session, workers, surface, Mock(spec=ToolbarView), card, self.actions
        )
        self.preview = WorkerResult(0, None, None, "翻译中…", "reading", session.cached)

    def poll(self, *results: WorkerResult) -> None:
        for result in results:
            self.flow.workers.results.put(result)
        self.flow.poll()

    @patch("inkwing.ui.overlay.flow.time.monotonic")
    def test_live_retry_preserves_the_same_error_until_recovery(self, clock):
        flow = self.flow
        clock.return_value = 10
        limited = WorkerResult.service_error(0, "服务限流，请稍后重试")
        self.poll(limited)
        self.assertEqual(flow.session.hint, "服务限流")
        self.assertEqual(flow.pending_note(), "服务限流  ·  稍后自动重试")
        self.assertEqual(flow.retry_at, 70)
        self.actions.display.assert_called_once()
        self.actions.display.reset_mock()
        flow.session.compact = True
        clock.return_value = 69
        flow.scan(0)
        flow.workers.submit.assert_not_called()
        clock.return_value = 70
        flow.scan(0)
        flow.workers.submit.assert_called_once()
        self.poll(self.preview)
        self.poll(limited)
        flow.surface.hide_layer.assert_not_called()
        self.actions.display.assert_not_called()
        self.actions.paint.assert_not_called()
        self.assertEqual(flow.retry_at, 130)
        clock.return_value = 131
        flow.scan(0)
        self.poll(self.preview, WorkerResult(0, (1, 2, 3), "阅读", ""))
        self.actions.display.assert_called_once()
        self.assertFalse(flow.retry_at)
        self.assertEqual(flow.session.answer, "阅读")
        self.actions.on_result.assert_called_with("阅读", "")
        flow.toolbar.bird.assert_called_once_with(True)

    def test_automatic_source_follows_the_result_and_keeps_quick_source_after_failed_refinement(self):
        flow = self.flow
        self.assertEqual(flow.session.automatic_sources, ())
        self.poll(WorkerResult(0, (1, 2, 3), "阅读", "", providers=(tr.MOZHI, tr.MEMORY)))
        self.assertEqual(flow.session.automatic_sources, ("Mozhi", "MyMemory"))
        flow.card.set_engine.assert_called_once_with(tr.MOZHI, tr.MEMORY)
        flow.card.set_engine.reset_mock()
        self.poll(self.preview)
        self.assertEqual(flow.session.automatic_sources, ("Mozhi", "MyMemory"))
        flow.card.set_engine.assert_not_called()
        self.poll(WorkerResult(0, None, "", "numeric validation", refined=True))
        self.assertEqual(flow.session.automatic_sources, ("Mozhi", "MyMemory"))
        self.poll(WorkerResult(0, (1, 2, 3), "本机译文", "", providers=("本机翻译",)))
        self.assertEqual(flow.session.automatic_sources, ("本机翻译",))
        self.poll(WorkerResult.service_error(0, "连接超时"))
        self.assertEqual(flow.session.automatic_sources, ())

    def test_view_change_during_retry_cannot_leave_spinner_active(self):
        flow = self.flow
        failure = WorkerResult.service_error(0, "连接超时")
        self.poll(failure)
        self.actions.display.reset_mock()
        flow.session.busy = True
        flow.surface.progress = True
        self.poll(self.preview, failure)
        self.actions.display.assert_called_once()
        self.assertFalse(flow.session.busy)

    def test_changed_image_can_use_local_terms_immediately(self):
        flow = self.flow
        self.poll(WorkerResult.service_error(0, "服务限流"))
        flow.surface.grab_source.return_value = Image.new("RGB", (80, 16), "black")
        flow.scan(0)
        flow.workers.submit.assert_called_once()
        self.assertFalse(flow.retry_at)

    def test_lost_capture_drops_both_preview_and_completion_before_the_next_key_tick(self):
        self.actions.current_translation.return_value = False
        self.flow.session.original = ""
        self.flow.session.cached = None
        self.poll(self.preview, WorkerResult(0, (1, 2, 3), "阅读", ""))
        self.assertFalse(self.flow.session.original)
        self.assertIsNone(self.flow.session.cached)
        self.assertFalse(self.flow.session.answer)
        self.actions.display.assert_not_called()
        self.actions.on_result.assert_not_called()
        self.flow.toolbar.bird.assert_not_called()

    def test_single_failure_keeps_source_without_automatic_retry(self):
        flow = self.flow
        flow.session.live = False
        self.poll(self.preview, WorkerResult.service_error(0, "连接超时"))
        self.assertEqual(flow.pending_note(), "连接超时  ·  可切换引擎")
        self.assertEqual(flow.session.cached, self.preview.cached)
        self.assertEqual(flow.session.original, "reading")
        self.actions.display.assert_called_once()
        flow.root.after.assert_called_once_with(25, flow.poll)
        flow.invalidate()
        self.assertFalse(flow.retry_at)
