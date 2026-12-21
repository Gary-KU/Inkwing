"""Local refinement must preserve protected facts and stay out of cloud routing."""

from pathlib import Path
from queue import Empty
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

from PIL import Image

from inkwing.config import settings
from inkwing.translate import custom, engine, refine, refine_quality
from inkwing.translate.glossary import Term
from inkwing.translate.terms import TermIndex
from inkwing.translate.workers import WorkerPool, WorkerResult
from tests.overlay_fixture import build_overlay

LINES = (((0, 0, 300, 18), "We ran 19/60 tests using Studio X 2.4 Pro."),)


class RefinementTests(TestCase):
    def test_changed_statistic_retries_natural_source_with_matching_terms(self):
        terms = TermIndex([Term("Studio X"), Term("internal-only")])
        infer = Mock(side_effect=[
            "我们使用 Studio X 2.4 Pro 运行了 19/61 项测试。",
            "我们使用 Studio X 2.4 Pro 运行了 19/60 项测试。",
        ])
        result = refine_quality.revise(LINES[0][1], "zh-CN", terms, infer)
        self.assertEqual(result, "我们使用 Studio X 2.4 Pro 运行了 19/60 项测试。")
        for i, call in enumerate(infer.call_args_list):
            self.assertEqual(call.args, (
                LINES[0][1], "zh-CN", (("Studio X 2.4 Pro", "Studio X 2.4 Pro"),), bool(i),
            ))

    def test_term_hint_is_advisory_when_the_numeric_facts_are_unchanged(self):
        infer = Mock(return_value="我们使用指定工具运行了 24 项测试。")
        text = "We ran 24 tests using Studio X."
        self.assertEqual(refine_quality.revise(text, "zh-CN", TermIndex([Term("Studio X")]), infer),
                         infer.return_value)
        infer.assert_called_once()

    def test_rejects_new_numbers_and_obvious_source_echo(self):
        terms = TermIndex([Term("Studio X")])
        for text, response, error in (
            ("Run 5 tests.", "执行 8 项测试。", "改动了数字"),
            ("Please read the technical instructions before opening the file.", "Please read the technical instructions before opening the file.", "可能不完整"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(engine.Unavailable, error):
                refine_quality.revise(text, "zh-CN", terms, Mock(return_value=response))

    def test_cached_ocr_refinement_does_not_start_ocr_or_read_network_settings(self):
        cloud = Mock()
        read = Mock(return_value=LINES)
        pool = WorkerPool(lambda *a, **k: (None,) * 3, cloud, read)
        pool.start()
        self.addCleanup(pool.close)
        with (
            patch.object(pool._refiner, "translate",
                         return_value=[(LINES[0][0], "较流畅的译文")]) as local,
            patch("inkwing.translate.workers.settings.read_flag", side_effect=AssertionError),
        ):
            pool.submit(7, Image.new("RGB", (320, 30)), LINES, 1, engine.AUTO, refine=True)
            done = pool.results.get(timeout=3)
        self.assertEqual((done.text, done.providers), ("较流畅的译文", (refine.LABEL,)))
        local.assert_called_once()
        self.assertEqual(local.call_args.args[0:2], (LINES, "zh-CN"))
        read.assert_not_called()
        cloud.translate.assert_not_called()

    def test_auto_local_route_applies_only_to_opted_in_long_single_captures(self):
        cloud = Mock()
        cloud.translate.side_effect = lambda *args: ("快速译文", args[3])
        prose = "The firmware release documents how power settings and retries work. " * 8
        long = ((LINES[0][0], prose),)
        pool = WorkerPool(lambda *a, **k: (None,) * 3, cloud, Mock())
        pool.start()
        self.addCleanup(pool.close)

        def send(data, *, live=False):
            pool.submit(1, Image.new("RGB", (320, 30)), data, 1, engine.AUTO, live=live)
            self.assertIsNone(pool.results.get(timeout=3).text)
            return pool.results.get(timeout=3)

        with (
            patch.object(settings, "read_flag", side_effect=lambda k: k == settings.AUTO_REFINE),
            patch.object(pool._refiner, "translate",
                         return_value=[(LINES[0][0], "混元译文")]) as local,
        ):
            for data, live in ((LINES, False), (long, True)):
                self.assertEqual(send(data, live=live).providers, (engine.AUTO,))
            local.assert_not_called()
            cloud.translate.reset_mock()
            self.assertEqual(send(long).providers, (refine.LABEL,))
            cloud.translate.assert_not_called()
            local.side_effect = engine.Unavailable("model failed")
            missed = send(long)
            self.assertEqual(missed.note, "model failed")
            cloud.translate.assert_not_called()
            pool._offline = Mock()
            self.assertEqual(send(long).providers, (engine.OFFLINE_PACK,))
            self.assertEqual(cloud.translate.call_args.args[3], engine.OFFLINE_PACK)

    def test_opted_in_custom_receives_only_technical_single_capture_and_preserves_quick_on_error(self):
        article = (
            "The repository tracks compiler latency and regression patches. "
            "Its runtime models and GPU benchmarks are evaluated before each release. "
        ) * 4
        long = ((LINES[0][0], article),)
        client = Mock()
        entered, release = Event(), Event()
        self.addCleanup(release.set)

        def convert(_, source, target, engine_id, active, **kw):
            if engine_id == engine.CUSTOM:
                self.assertTrue(kw["stream"])
                self.assertEqual(kw["service"], profile)
                entered.set()
                release.wait(3)
                if active():
                    raise engine.Unavailable("configured provider failed")
                raise InterruptedError
            if engine_id == engine.OFFLINE_PACK:
                self.assertTrue(entered.wait(2), "refinement did not start in parallel")
                return "可用快译", "OPUS"
            return "普通快译", engine_id

        client.translate.side_effect = convert
        profile = custom.service(custom.OPENAI, "https://test.example", "mock-model")
        pool = WorkerPool(Mock(return_value=("projection",)), client, Mock())
        pool.service = profile
        pool._offline = Mock()
        pool.start()
        self.addCleanup(pool.close)
        self.enterContext(patch.object(
            settings, "read_flag", side_effect=lambda key: key == settings.TECH_CUSTOM_FIRST,
        ))

        def select(number, lines, *, live=False):
            pool.submit(number, Image.new("RGB", (320, 30)), lines, 1, engine.AUTO, live=live)
            self.assertIsNone(pool.results.get(timeout=3).text)
            return pool.results.get(timeout=3)

        self.assertEqual(select(1, LINES).text, "普通快译")
        self.assertEqual(select(2, long, live=True).text, "普通快译")
        entered.clear()
        client.translate.reset_mock()
        provisional = select(3, long)
        self.assertTrue(provisional.provisional)
        self.assertEqual(provisional.text, "可用快译")
        release.set()
        failure = pool.results.get(timeout=3)
        self.assertTrue(failure.refined)
        self.assertEqual(failure.note, "configured provider failed")
        self.assertEqual({call.args[3] for call in client.translate.call_args_list},
                         {engine.OFFLINE_PACK, engine.CUSTOM})

        entered.clear()
        release.clear()
        provisional = select(4, long)
        self.assertTrue(provisional.provisional)
        pool.cancel()
        release.set()
        with self.assertRaises(Empty):
            pool.results.get(timeout=0.1)

    def test_no_runtime_before_install_and_configured_cloud_api_cannot_be_used(self):
        client = refine.Refiner()
        with (
            patch.object(refine.refine_pack, "installed", return_value=False),
            patch.object(refine.subprocess, "Popen", side_effect=AssertionError) as process,
            self.assertRaisesRegex(engine.Unavailable, "下载本机精译"),
        ):
            client.translate(LINES, "zh-CN", None, lambda: True)
        process.assert_not_called()


class RefinerLifetimeTests(TestCase):
    def setUp(self):
        self.root = Path("models")
        self.client = refine.Refiner(self.root)
        self.addCleanup(self.client.close)
        self.first = Mock(poll=Mock(return_value=None))
        self.second = Mock(poll=Mock(return_value=None))
        self.launch = self.enterContext(patch.object(refine.subprocess, "Popen", side_effect=[self.first, self.second]))
        self.timer = self.enterContext(patch.object(refine.threading, "Timer"))
        self.timer.side_effect = lambda delay, callback: Mock(expire=callback)
        self.enterContext(patch.object(refine.refine_pack, "installed", return_value=True))
        self.enterContext(patch.object(refine, "_free_port", side_effect=[17342, 17343]))
        self.enterContext(patch.object(refine.secrets, "token_urlsafe", side_effect=["first-key", "second-key"]))
        self.requests = self.enterContext(patch.object(refine, "_request", side_effect=self.reply))

    def reply(self, port, key, path, timeout, body=None):
        if path == "/v1/models":
            return {"data": [{"id": refine._ALIAS}]}
        if path == "/health":
            return {"status": "ok"}
        return {"choices": [{"finish_reason": "stop", "message": {
            "content": "我们用 Studio X 2.4 Pro 运行了 19/60 项测试。",
        }}]}

    def translate(self):
        return self.client.translate(LINES, "zh-CN", None, lambda: True)

    def test_warm_runtime_reuses_token_and_ignores_expired_old_timer(self):
        self.translate()
        first_idle = self.client._timer
        self.client.cancel_active()
        self.translate()
        self.assertEqual(self.launch.call_count, 1)
        first_idle.cancel.assert_called_once()
        first_idle.expire()
        self.first.terminate.assert_not_called()
        self.assertEqual([req.args[:2] for req in self.requests.call_args_list], [(17342, "first-key")] * 4)
        self.assertEqual(self.timer.call_args.args[0], 180)
        self.client._timer.expire()
        self.first.terminate.assert_called_once()
        self.first.wait.assert_called_once()
        self.translate()
        self.assertEqual(self.launch.call_count, 2)
        args = self.launch.call_args.args[0]
        self.assertEqual(args[args.index("--host") + 1], "127.0.0.1")
        self.assertEqual(args[args.index("-ngl") + 1], "0")
        self.assertEqual(args[args.index("--api-key") + 1], "second-key")

    def test_cancelled_active_session_is_reaped_and_close_reaps_idle(self):
        with self.client._session(self.root, lambda: True):
            self.client.cancel_active()
            self.first.terminate.assert_called_once()
        self.first.wait.assert_called_once()
        self.translate()
        self.client.close()
        self.second.terminate.assert_called_once()
        self.second.wait.assert_called_once()
        with self.assertRaises(InterruptedError):
            self.translate()

    def test_zero_idle_keeps_one_shot_mode_available(self):
        self.client._idle_seconds = 0
        self.translate()
        self.first.wait.assert_called_once()
        self.timer.assert_not_called()


class RefinementFlowTests(TestCase):
    def setUp(self):
        self.app = app = build_overlay()
        app.session.phase = "run"
        app.session.region = (0, 0, 320, 30)
        app.session.cached = (Image.new("RGB", (320, 30)), LINES)
        app.session.answer = "fast result"
        app.session.layers = (1, 2, 3)
        app.current_translation = Mock(return_value=True)
        app.refine_feedback = Mock()
        app.display = Mock()

    def test_failed_or_stale_refinement_keeps_fast_result(self):
        app = self.app
        app.flow.refine()
        self.assertTrue(app.session.refining)
        self.assertEqual(app.workers.submit.call_args.kwargs, {"refine": True})
        self.assertEqual(app.session.answer, "fast result")
        app.workers.results.put(WorkerResult(app.session.epoch, None, "", "failed"))
        app.flow.poll()
        self.assertFalse(app.session.refining)
        self.assertEqual(app.session.answer, "fast result")
        self.assertEqual(app.session.layers, (1, 2, 3))
        app.display.assert_not_called()
        app.flow.refine()
        stale = app.session.epoch
        app.flow.refine()
        app.workers.results.put(WorkerResult(stale, (4, 5, 6), "late", ""))
        app.flow.poll()
        self.assertEqual(app.session.answer, "fast result")

    def test_background_result_waits_one_paint_cycle_and_does_not_erase_quick_on_failure(self):
        app = self.app
        ticket = app.session.epoch
        app.workers.results.put(WorkerResult(ticket, (1, 3, 5), "quick", "", provisional=True))
        app.workers.results.put(WorkerResult(ticket, None, "", "failed", refined=True))
        app.flow.poll()
        self.assertEqual(app.session.answer, "quick")
        app.display.assert_called_once()
        app.flow.poll()
        self.assertEqual(app.session.answer, "quick")
        app.refine_feedback.assert_called_once_with("failed")
        app.workers.results.put(WorkerResult(ticket, (2, 4, 6), "polished", "", refined=True))
        app.flow.poll()
        self.assertEqual(app.session.answer, "polished")
        self.assertEqual(app.session.history, [(app.session.original, "polished")])

    def test_finish_from_ocr_restores_translation_views_without_saving_engine(self):
        app = self.app
        app.session.engine = engine.OCR_ONLY
        app.flow.refine()
        app.workers.results.put(
            WorkerResult(app.session.epoch, (4, 5, 6), "refined", "", providers=(refine.LABEL,))
        )
        app.flow.poll()
        self.assertFalse(app.session.showing_ocr)
        self.assertEqual(app.session.engine, engine.OCR_ONLY)
        self.assertEqual(app.session.answer, "refined")
        app.card.set_engine.assert_called_once_with(refine.LABEL)
        app.display.assert_called_once()
