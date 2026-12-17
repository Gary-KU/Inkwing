"""Offline smoke tests. Run on Windows x64 with py -3.12 -B test_code.py."""

import json
import queue
import threading
import unittest
from unittest.mock import MagicMock, patch

from crow_overlay_app.code_reader import engine, profiles
from crow_overlay_app.code_reader.annotations import annotate
from crow_overlay_app.code_reader.controller import CodeReaderController
from crow_overlay_app.code_reader.engine import _parse, explain, validate_service
from crow_overlay_app.code_reader.quick import preview as local_preview
from crow_overlay_app.config import providers, settings
from crow_overlay_app.ocr.code import recognize_layout
from crow_overlay_app.ui.reader.editor import CodeEditorPane
from crow_overlay_app.ui.reader.inline import changed, frost_color, moved, render, surroundings
from crow_overlay_app.ui.core.menu_art import render as menu_image
from crow_overlay_app.ui.core.theme import THEMES
from PIL import Image, ImageDraw, ImageFont


class ModelTests(unittest.TestCase):
    def test_frost_bands_preserve_selected_pixels(self):
        work = (-1920, 0, 0, 1040)
        for area in ((-1850, 50, -500, 700), (-2100, 80, -900, 180), work):
            bands = surroundings(area, work)
            mask = Image.new("L", (1920, 1040), 0)
            for x, y, r, b in bands:
                rect = (1920 + x, y, 1920 + r, b)
                self.assertIsNone(mask.crop(rect).getbbox())
                mask.paste(255, rect)
            x, y, r, b = area
            self.assertIsNone(mask.crop((1920 + x, y, 1920 + r, b)).getbbox())
            self.assertEqual(mask.histogram()[0], (r - max(x, -1920)) * (b - y))
        self.assertLess(frost_color(Image.new("L", (8, 8), 28))[0], 30)
        self.assertGreater(frost_color(Image.new("L", (8, 8), 245))[0], 230)

    def test_popover_hit_regions(self):
        rows = [
            dict(kind="back", label="外观"),
            dict(kind="separator"),
            dict(kind="radio", label=THEMES[0], selected=True),
            dict(kind="command", label="实时翻译", shortcut="Alt + Shift + X"),
        ]
        for theme in THEMES:
            for scale in (0.9, 1.25):
                image, hits = menu_image(rows, theme, hover=3, scale=scale)
                self.assertEqual(len(hits), len(rows))
                self.assertEqual(image.getpixel((0, 0))[3], 0)
                self.assertIsNone(hits[1])
                self.assertLess(hits[0][3], hits[2][1])
                self.assertLess(hits[-1][3], image.height)

    @patch.object(settings, "winreg")
    def test_fast_is_opt_in_and_model_specific(self, registry):
        registry.QueryValueEx.return_value = ('{"model":"gpt-6.2-sol","effort":"low"}', 1)
        self.assertFalse(profiles.fast_enabled("gpt-6.2-sol"))
        profiles.save_speed(providers.CODEX, "gpt-6.2-sol", "low", fast=True)
        registry.QueryValueEx.return_value = (registry.SetValueEx.call_args.args[-1], 1)
        self.assertTrue(profiles.fast_enabled("gpt-6.2-sol"))
        self.assertFalse(profiles.fast_enabled("gpt-6.3-astra"))
        self.assertFalse(profiles.fast_enabled("CLI 默认"))

    @patch.object(settings, "winreg")
    def test_default_speed_and_saved_choice(self, registry):
        registry.QueryValueEx.side_effect = FileNotFoundError()
        self.assertEqual(profiles.speed(providers.CODEX), ("gpt-6.2-sol", "low"))
        self.assertEqual(profiles.speed(providers.DEEPSEEK), ("deepseek-flash", "none"))
        self.assertEqual(profiles.speed(providers.QWEN), ("qwen-flash", "none"))
        self.assertEqual(profiles.speed(providers.CUSTOM), ("", "default"))
        registry.QueryValueEx.side_effect = None
        registry.QueryValueEx.return_value = ('{"model":"gpt-6-luna","effort":"high"}', 1)
        self.assertEqual(profiles.speed(providers.CODEX), ("gpt-6-luna", "high"))
        registry.QueryValueEx.return_value = ('{"model":"old","effort":"unsupported"}', 1)
        self.assertEqual(profiles.speed(providers.CODEX), ("gpt-6.2-sol", "low"))

    @patch.object(settings, "winreg")
    def test_inline_opt_in_is_bound_to_endpoint_and_model(self, registry):
        service = (engine.DEEP_URL, "deepseek-flash", "fake")
        profiles.set_hud(service, service[1], True)
        saved = registry.SetValueEx.call_args.args[-1]
        registry.QueryValueEx.return_value = (saved, 1)
        self.assertTrue(profiles.hud_enabled(service, service[1]))
        self.assertFalse(profiles.hud_enabled(service, "deepseek-v4-pro"))
        self.assertFalse(profiles.hud_enabled((engine.LOCAL_URL, service[1], ""), service[1]))
        self.assertFalse(profiles.hud_enabled(None, "gpt-6.2-sol"))

    @patch.object(profiles, "hud_enabled", return_value=False)
    def test_toolbar_model_switch_stays_on_endpoint_and_rechecks_hud(self, consent):
        window = MagicMock()
        window.settings = None
        window.service = (engine.DEEP_URL, "deepseek-flash", "fake")
        window.model_name, window.effort = "deepseek-flash", "none"
        controller = CodeReaderController(window)
        window.sync_hud.side_effect = controller.sync_hud
        controller.hud_enabled = True
        controller.notes_cache[b"previous"] = {}
        controller.select_model("deepseek-v4-pro")
        self.assertEqual(window.service, (engine.DEEP_URL, "deepseek-v4-pro", "fake"))
        self.assertEqual(window.model_name, "deepseek-v4-pro")
        self.assertFalse(controller.hud_enabled)
        self.assertFalse(controller.notes_cache)
        controller.select_model("qwen-plus")
        self.assertEqual(window.model_name, "deepseek-v4-pro")
        consent.assert_called_once_with(window.service, "deepseek-v4-pro")

    def test_provider_options(self):
        deep = engine.options(engine.DEEP_URL, "deepseek-flash", "max")
        self.assertEqual(deep["thinking"], {"type": "enabled"})
        self.assertEqual(deep["reasoning_effort"], "max")
        self.assertEqual(
            engine.options(engine.QWEN_URL, "qwen-flash", None), {"enable_thinking": False}
        )
        self.assertEqual(
            engine.options(engine.QWEN_URL, "qwen-plus", "on"), {"enable_thinking": True}
        )
        self.assertEqual(
            engine.options(engine.LOCAL_URL, "local", None), {"reasoning_effort": "none"}
        )
        self.assertEqual(engine.options("https://example.org/chat/completions", "other", None), {})

    @patch.object(engine, "_idle", new_callable=queue.LifoQueue)
    @patch("requests.Session")
    def test_stream_previews_and_cancel(self, session, idle):
        def packet(**delta):
            return b"data: " + json.dumps({"choices": [{"delta": delta}]}).encode()

        response = session.return_value.post.return_value.__enter__.return_value
        response.status_code = 200
        response.headers = {"Content-Type": "text/event-stream; charset=utf-8"}
        response.iter_lines.return_value = [
            b": keepalive",
            packet(reasoning_content="private"),
            packet(content='{"language":"Python","summary":"求'),
            packet(content='和","comments":[{"line":9,"text":"越界"},'),
            packet(content='{"line":1,"text":"# 初'),
            packet(content='始值"},'),
            packet(content='{"line":2,"text":"累加"}]}'),
            b"data: [DONE]",
        ]
        service = (engine.DEEP_URL, "deepseek-flash", "fake")
        previews = []
        result = explain("s = 0\ns += n", threading.Event(), service, partial=previews.append)
        body = session.return_value.post.call_args.kwargs["json"]
        self.assertTrue(body["stream"])
        self.assertEqual(body["thinking"], {"type": "disabled"})
        self.assertNotIn("reasoning_effort", body)
        self.assertEqual([p["summary"] for p in previews], ["求和"] * 3)
        self.assertEqual(
            [p["comments"] for p in previews], [{}, {1: "初始值"}, {1: "初始值", 2: "累加"}]
        )
        self.assertEqual(previews[-1], result)

        cancel = threading.Event()
        previews.clear()

        def stop(preview):
            previews.append(preview)
            cancel.set()

        with self.assertRaises(InterruptedError):
            explain("s = 0\ns += n", cancel, service, partial=stop)
        self.assertEqual(len(previews), 1)
        session.assert_called_once()  # Same endpoint and key reuse the idle session.

    @patch.object(engine, "_executable", return_value="codex.exe")
    @patch.object(engine.subprocess, "Popen")
    def test_codex_rejects_unconfirmed_answer_on_failure(self, popen, executable):
        process = popen.return_value.__enter__.return_value
        process.stdout = [
            b'{"type":"item.completed","item":{"type":"agent_message","text":"draft"}}',
            b'{"type":"turn.failed"}',
        ]
        process.returncode = 1
        previews = []
        with self.assertRaises(RuntimeError):
            engine._request(
                b"example",
                threading.Event(),
                MagicMock(),
                "gpt-6.2-sol",
                "low",
                previews.append,
                fast=True,
            )
        self.assertIn('service_tier="fast"', popen.call_args.args[0])
        self.assertFalse(previews)

    @patch.object(engine, "_executable", return_value="codex.exe")
    @patch.object(engine, "Path")
    @patch.object(engine.tempfile, "TemporaryDirectory")
    @patch.object(engine.subprocess, "Popen")
    def test_codex_publishes_before_process_exit(self, popen, temp, path, executable):
        answer = json.dumps(
            dict(language="Python", summary="求和", comments=[dict(line=1, text="累加")])
        )
        process = popen.return_value.__enter__.return_value
        process.stdout = [
            json.dumps(
                dict(type="item.completed", item=dict(type="agent_message", text=answer))
            ).encode(),
            b'{"type":"turn.completed"}',
        ]
        process.returncode = 0
        release, cleaned = threading.Event(), threading.Event()
        process.wait.side_effect = lambda: release.wait(3)
        temp.return_value.__exit__.side_effect = lambda *_: cleaned.set()
        try:
            self.assertEqual(explain("s += n", threading.Event())["comments"], {1: "累加"})
            self.assertFalse(cleaned.is_set())
            args = popen.call_args.args[0]
            self.assertIn('model_reasoning_effort="low"', args)
            self.assertNotIn('service_tier="fast"', args)
            self.assertEqual(args[args.index("--model") + 1], "gpt-6.2-sol")
        finally:
            release.set()
            self.assertTrue(cleaned.wait(2))


class CodeTests(unittest.TestCase):
    def test_local_hints_are_labelled_and_keep_line_numbers(self):
        res = local_preview("def avg(items):\n\n    return sum(items) / len(items)")
        self.assertTrue(res["local"])
        self.assertEqual(list(res["comments"]), [3])
        self.assertIn("空序列", res["comments"][3])
        res = local_preview("if (ptr == NULL)\n    return -EINVAL;\nflags |= BIT(4);")
        self.assertEqual(list(res["comments"]), [1, 2, 3])
        self.assertIn("掩码", local_preview("x &= ~mask;")["comments"][1])
        self.assertIn("JSON", local_preview("data = JSON.parse(text);")["comments"][1])

    def test_local_hints_skip_unrecognized_code_strings_and_comments(self):
        for sample in (
            "",
            "x = lookup(key)",
            "a" * 12001,
            "/* malloc(5); */",
            "/*\n    return -EINVAL;\n*/",
            "# ret = readl(dev)",
            'print("await fetch(url)")',
            'const char *s = "malloc(30)";',
        ):
            self.assertIsNone(local_preview(sample), sample)

    def test_sidebar_animation_does_not_detach_code(self):
        initial = Image.new("L", (940, 130), 22)
        boxes = {1: (20, 16, 260, 42)}
        frame = initial.copy()
        ImageDraw.Draw(frame).rectangle((800, 48, 813, 61), fill=210)
        self.assertFalse(moved(initial, frame, boxes))
        ImageDraw.Draw(frame).rectangle((20, 16, 21, 41), fill=220)
        self.assertFalse(moved(initial, frame, boxes))
        ImageDraw.Draw(frame).rectangle((22, 18, 172, 32), fill=190)
        self.assertTrue(moved(initial, frame, boxes))

    def test_lose_anchor_keeps_request_and_visible_result(self):
        r = CodeReaderController(MagicMock())
        r.job, r.hud_pending = threading.Event(), True
        r.hud_area, r.hud_result = (100, 120, 350, 210), None
        r.hud, r.inline = MagicMock(), MagicMock()
        r.detach_hud()
        self.assertTrue(r.hud_pending)
        self.assertFalse(r.job.is_set())
        r.capture_info = (r.hud_area, None, {}, 2)
        r.window.alpha.get.return_value = 95
        r.inline.refresh.return_value = 0
        r.update_hud(
            dict(language="Python", summary="示例", comments={2: "把数值翻倍"}), final=True
        )
        self.assertIn("把数值翻倍", r.hud.display.call_args.args[-1])
        self.assertFalse(r.job.is_set())
        self.assertFalse(r.hud_pending)
        r.dismiss_hud()
        r.hud.hide.assert_called_once()

    def test_long_highlight_finishes_in_yielding_batches(self):
        pane = CodeEditorPane.__new__(CodeEditorPane)
        pane.root = MagicMock()
        pane._jobs = {}
        pane.output = MagicMock()
        source = MagicMock()
        source.index.return_value = "900.10"
        source.get.return_value = "return sum(items) + 1"
        pending = []
        pane.root.after.side_effect = lambda delay, callback: pending.append(callback) or "job"
        pane.highlight(source)
        self.assertTrue(pending)
        self.assertLess(source.get.call_count, 900)
        while pending:
            pending.pop(0)()
        spans = [a for call in source.tag_add.call_args_list for a in call.args[1:]]
        self.assertIn("900.0", spans)
        self.assertEqual(source.get.call_count, 900)
        self.assertFalse(pane._jobs)

    @patch("crow_overlay_app.code_reader.controller.profiles.fast_enabled", return_value=False)
    @patch("crow_overlay_app.code_reader.controller.explain")
    def test_offline_controller_cache_and_stale_preview(self, backend, fast):
        self.enterContext(patch("crow_overlay_app.platform.sound.notify_ready"))
        window = MagicMock()
        window.settings = window.service = None
        window.effort, window.model_name = "low", "example"
        window.editor.viewing = window.editor.demo = False
        window.editor.result = None
        window.editor.text.return_value = "x = lookup(key)"
        controller = CodeReaderController(window)
        result = {"language": "Python", "comments": {1: "查找值"}, "summary": "取值"}
        backend.return_value = result
        controller.generate()
        kind, payload = controller.events.get(timeout=2)
        self.assertEqual(kind, "result")
        controller.receive(*payload)
        controller.preview(payload[0], {"comments": {1: "迟到的结果"}})
        controller.generate()
        self.assertEqual(backend.call_count, 1)
        self.assertEqual(window.editor.finish.call_count, 2)
        window.editor.finish.assert_called_with(result)

    def test_source_is_preserved(self):
        source = "def f(a):\n\treturn a + 1\n\n"
        raw = dict(
            language="Python",
            summary="返回后继值",
            comments=[
                dict(line=2, text="计算\n下一个值"),
                dict(line=99, text="越界"),
                dict(line=3, text="空白"),
                dict(line=2, text="重复"),
            ],
        )
        notes = _parse(json.dumps(raw), source.split("\n"))
        text, rows = annotate(source, notes)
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
        layer, count = render(gray, boxes, {1: "示例"}, "// ", 0.80)
        self.assertEqual(count, 1)
        self.assertGreater(layer.getbbox()[0], 200)
        self.assertLessEqual(layer.getextrema()[3][1], 204)
        after = gray.copy()
        ImageDraw.Draw(after).rectangle((232, 10, 246, 40), fill=245)
        self.assertTrue(changed(gray, after))
        self.assertFalse(changed(gray, gray))
        self.assertEqual(render(after, boxes, {1: "示例"}, "// ", 0.90)[1], 0)

    def test_ocr(self):
        source = "def double(value):\n    return value * 2"
        image = Image.new("RGB", (522, 130), "#151825")
        ImageDraw.Draw(image).multiline_text(
            (15, 12), source, fill="white", font=ImageFont.truetype("consola.ttf", 24), spacing=8
        )
        text, boxes = recognize_layout(image)
        self.assertEqual(text, source)
        self.assertGreater(boxes[2][0], boxes[1][0])
        self.assertGreater(boxes[2][1], boxes[1][3])


if __name__ == "__main__":
    unittest.main()
