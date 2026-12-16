"""End-to-end routing policy for offline and automatic translation, without networking."""

import io
import json
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from crow_overlay_app.config import settings
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate import offline
from crow_overlay_app.ui.actions import OverlayActions


class LocalTranslationTests(TestCase):
    def setUp(self):
        self.local = Mock()
        self.local.translate.return_value = "本机结果"
        self.client = tr.Translator(offline=self.local)
        self.client.cached = Mock(return_value="在线结果")
        self.flag = self.enterContext(patch.object(settings, "read_flag", return_value=True))

    def test_isolated_greetings_do_not_trigger_model_loops_or_online_fallback(self):
        for text, expected in (
            ("Good morning", "早上好"),
            ("Good evening.", "晚上好。"),
            ("Good Night!", "晚安！"),
            ("Good afternoon", "下午好"),
        ):
            for mode in (tr.AUTO, tr.OFFLINE_PACK):
                self.assertEqual(
                    self.client.translate(text, "auto", "", mode), (expected, "本地词条")
                )
        self.local.translate.assert_not_called()
        self.client.cached.assert_not_called()
        for text in ("Good morning everyone", "Good night?", "GOOD NIGHT", "hello world.py"):
            self.assertEqual(
                self.client.translate(text, "en", "zh-CN", tr.OFFLINE_PACK)[1], "本机翻译"
            )
        self.assertEqual(
            self.client.translate("Good morning", "en", "zh-CN", tr.GOOGLE)[1], tr.GOOGLE
        )

    def test_auto_uses_both_local_directions_before_http(self):
        for text, pair in (("Hello", "en_zh"), ("早上好", "zh_en")):
            self.assertEqual(
                self.client.translate(text, "auto", "", tr.AUTO), ("本机结果", "本机翻译")
            )
            self.assertEqual(self.local.translate.call_args.args[:2], (text, pair))
            self.client.translate(text, "auto", "", tr.AUTO)
        self.assertEqual(self.local.translate.call_count, 2)
        self.client.cached.assert_not_called()
        self.flag.assert_called_with(settings.OFFLINE_FIRST)

    def test_disabled_preference_and_explicit_providers_do_not_use_offline_answer(self):
        self.client.translate("Hello", "auto", "", tr.AUTO)
        self.flag.return_value = False
        for mode in (tr.AUTO, tr.GOOGLE, tr.MOZHI, tr.MEMORY):
            self.assertEqual(self.client.translate("Hello", "auto", "", mode)[0], "在线结果")
        self.local.translate.assert_called_once()

    def test_offline_failure_cancellation_and_unsupported_languages_never_send(self):
        self.local.translate.side_effect = tr.Unavailable("模型不可用")
        for text in ("你好", "Hello", "こんにちは"):
            with self.assertRaises(tr.Unavailable):
                self.client.translate(text, "auto", "", tr.OFFLINE_PACK)
        with patch.object(tr.Translator, "_plan", side_effect=AssertionError("must stay local")):
            with self.assertRaisesRegex(tr.Unavailable, "安装"):
                tr.Translator().translate("Hello", "auto", "", tr.OFFLINE_PACK)
            self.assertEqual(
                self.client.translate("Open file", "auto", "", tr.OFFLINE_PACK)[0], "打开文件"
            )
        stop = Event()

        def cancel(*_):
            stop.set()
            raise tr.Unavailable("取消")

        self.local.translate.side_effect = cancel
        with self.assertRaises(InterruptedError):
            self.client.translate("Hello", "auto", "", tr.AUTO, lambda: not stop.is_set())
        self.client.cached.assert_not_called()

    def test_auto_falls_back_only_after_local_failure(self):
        self.local.translate.side_effect = tr.Unavailable("不可用")
        self.assertEqual(
            self.client.translate("Hello", "auto", "", tr.AUTO), ("在线结果", tr.GOOGLE)
        )
        self.local.translate.assert_called_once()
        self.client.cached.assert_called_once()

    def test_menu_keeps_offline_only_and_online_fallback_distinct(self):
        actions = SimpleNamespace(session=SimpleNamespace(engine=tr.AUTO), change_engine=Mock())
        with patch.object(offline, "installed", return_value=False):
            rows = OverlayActions.engine_rows(actions)
            self.assertTrue(
                next(r for r in rows if r.get("label", "").startswith(tr.OFFLINE_PACK))["disabled"]
            )
            self.assertFalse(any(r.get("label") == "本机优先" for r in rows))
        with (
            patch.object(offline, "installed", return_value=True),
            patch.object(settings, "write_flag") as write,
        ):
            toggle = next(
                row for row in OverlayActions.engine_rows(actions) if row.get("label") == "本机优先"
            )
            self.assertTrue(toggle["selected"])
            toggle["command"]()
            write.assert_called_once_with(settings.OFFLINE_FIRST, False)
            actions.change_engine.assert_called_once_with(tr.AUTO)

    def test_private_pipe_reuses_process_without_text_in_command_line(self):
        with patch.object(offline.subprocess, "Popen") as popen:
            worker = popen.return_value
            worker.poll.return_value = None
            worker.stdin = io.BytesIO()
            worker.stdout = io.BytesIO(b'{"text":"first"}\n{"text":"second"}\n')
            client = offline.OfflineClient()
            for expected in ("first", "second"):
                self.assertEqual(
                    client.translate("private\npayload", "en_zh", lambda: True), expected
                )
            popen.assert_called_once()
            self.assertEqual(len(popen.call_args.args[0]), 1)
            self.assertNotIn("private", str(popen.call_args.args))
            self.assertEqual(
                [json.loads(line)["text"] for line in worker.stdin.getvalue().splitlines()],
                ["private\npayload"] * 2,
            )
            client.close()
            worker.terminate.assert_called_once()

    def test_cancelled_pipe_is_not_reused(self):
        stop, release = Event(), Event()
        self.addCleanup(release.set)

        def stall(*_):
            stop.set()
            release.wait(1)
            return b""

        with patch.object(offline.subprocess, "Popen") as popen:
            worker = popen.return_value
            worker.stdout.readline.side_effect = stall
            client = offline.OfflineClient()
            with self.assertRaises(InterruptedError):
                client.translate("Hello", "en_zh", lambda: not stop.is_set())
            worker.terminate.assert_called_once()
            self.assertIsNone(client._process)
