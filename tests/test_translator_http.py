"""End-to-end HTTP checks with an ephemeral loopback translator, never a public service."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import TestCase
from unittest.mock import Mock, patch

from inkwing.translate import custom
from inkwing.translate import engine as tr
from inkwing.translate.workers import WorkerPool
from inkwing.translate.glossary import Term
from inkwing.translate.terms import TermIndex
from PIL import Image


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, self.headers.get("Authorization"), data))
        if self.path == "/stream/chat/completions":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.end_headers()
            for message in (
                b": ping\r\n\r\n", b'data: {"choices":[{"delta":{"role":"assistant"}}]}\r\n\r\n',
                ("data: " + json.dumps({"choices": [{"delta": {"content": "就绪"}}]}, ensure_ascii=False)
                 + "\n\n").encode(),
                b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n',
                b"data: [DONE]\n\n",
            ):
                self.wfile.write(message)
            return
        if self.path == "/translate":
            result = {"translatedText": "已就绪"}
        elif self.path == "/v1/chat/completions":
            result = {"choices": [{"message": {"content": "已经就绪"}}]}
        else:
            self.send_response(307)
            self.send_header("Location", "/translate")
            self.end_headers()
            return
        body = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class LoopbackTests(TestCase):
    def setUp(self):
        server = HTTPServer(("127.0.0.1", 0), Handler)
        server.calls = self.calls = []
        self.base = f"http://127.0.0.1:{server.server_port}"
        self.addCleanup(server.server_close)
        worker = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        self.addCleanup(worker.join, 1)
        self.addCleanup(server.shutdown)
        self.translator = tr.Translator()
        self.chat = custom.service(custom.OPENAI, self.base, "mock-model", "local-test")
        self.libre = custom.service(custom.LIBRE, self.base, "", "local-test")

    def translate(self, service):
        return self.translator.translate("Ready", "en", "zh-CN", tr.CUSTOM, service=service)

    def test_same_text_different_destinations_do_not_share_results_or_headers(self):
        self.assertEqual(self.translate(self.chat), ("已经就绪", custom.OPENAI))
        self.assertEqual(self.translate(self.libre), ("已就绪", custom.LIBRE))
        chat, libre = self.calls
        self.assertEqual(chat[:2], ("/v1/chat/completions", "Bearer local-test"))
        self.assertEqual(chat[2]["messages"][-1], {"role": "user", "content": "Ready"})
        self.assertEqual(
            libre,
            (
                "/translate",
                None,
                {
                    "q": "Ready",
                    "source": "en",
                    "target": "zh",
                    "format": "text",
                    "api_key": "local-test",
                },
            ),
        )

    def test_llm_prompt_contains_only_matched_terms_and_original_user_text(self):
        text = "The Lab tool is ready."
        index = TermIndex([Term("Lab tool", "实验工具"), Term("internal-client", "private-target")])
        self.assertEqual(self.translator.translate(
            text, "en", "zh-CN", tr.CUSTOM, service=self.chat, terms=index
        ), ("已经就绪", custom.OPENAI))
        messages = self.calls[0][2]["messages"]
        self.assertEqual(messages[1]["content"], text)
        self.assertIn('"Lab tool":"实验工具"', messages[0]["content"])
        self.assertNotIn("private-target", str(messages))
        self.assertNotIn("[T1]", str(messages))
        self.assertEqual(self.translator.translate(
            "Lab tool", "en", "zh-CN", tr.CUSTOM, service=self.chat, terms=index
        ), ("实验工具", "本地词条"))
        self.assertEqual(len(self.calls), 1)

    def test_translation_model_templates_still_use_one_user_turn(self):
        for model in ("translategemma:4b", "hy-mt-1.8b"):
            with self.subTest(model=model):
                messages = custom._messages(model, "Read XYZ", "en", "zh-CN", (("XYZ", "XYZ"),))
                self.assertEqual(len(messages), 1)
                self.assertEqual(messages[0]["role"], "user")
                self.assertIn('"XYZ":"XYZ"', messages[0]["content"])
                self.assertTrue(messages[0]["content"].endswith("\n\nRead XYZ"))

    def test_openai_sse_accepts_only_translation_text_and_uses_selected_preset(self):
        profile = custom.service(custom.OPENAI, self.base + "/stream", "mock-model", preset="research")
        parts = []
        self.assertEqual(custom.translate(profile, "Ready", "en", "zh-CN", on_delta=parts.append), "就绪")
        self.assertEqual(parts, ["就绪"])
        body = self.calls[0][2]
        self.assertTrue(body["stream"])
        self.assertIn("formal research prose", body["messages"][0]["content"])
        self.assertEqual(body["messages"][1]["content"], "Ready")

    def test_stream_parsing_bounds_cancellation_and_ollama_terminal_state(self):
        payload = ('{"message":{"content":"就绪"},"done":false}\n'
                   '{"message":{"content":"。"},"done":true}\n').encode()
        response = Mock()
        response.iter_content.return_value = [payload[:25], payload[25:]]
        self.assertEqual(custom._stream_answer(response, custom.OLLAMA, lambda: True, None), "就绪。")
        response.iter_content.return_value = [b'{"done":false}\n']
        with self.assertRaisesRegex(tr.Unavailable, "不完整"):
            custom._stream_answer(response, custom.OLLAMA, lambda: True, None)
        response.iter_content.return_value = [payload]
        with patch.object(custom, "_MAX_REPLY_BYTES", 8), self.assertRaisesRegex(tr.Unavailable, "返回异常"):
            custom._stream_answer(response, custom.OLLAMA, lambda: True, None)

        cancelled = threading.Event()
        def source():
            yield payload.splitlines(keepends=True)[0]
            self.fail("Reader consumed more bytes after cancellation")
        response.iter_content.side_effect = lambda _: source()
        with self.assertRaises(InterruptedError):
            custom._stream_answer(response, custom.OLLAMA, lambda: not cancelled.is_set(),
                                  lambda _: cancelled.set())

    def test_no_redirect_or_default_service_after_failure_or_missing_profile(self):
        redir = custom.service(custom.LIBRE, self.base + "/moved", "")
        with patch.object(self.translator, "cached", side_effect=AssertionError) as builtin:
            with self.assertRaisesRegex(tr.Unavailable, "跳转"):
                self.translate(redir)
            with self.assertRaisesRegex(tr.Unavailable, "配置"):
                self.translate(None)
            builtin.assert_not_called()
        self.assertEqual([entry[0] for entry in self.calls], ["/moved/translate"])

    def test_service_frozen_before_ocr(self):
        entered, allow = threading.Event(), threading.Event()

        def recognize(image):
            entered.set()
            if not allow.wait(3):
                raise TimeoutError
            return [((0, 0, 60, 20), "Ready")]

        pool = WorkerPool(lambda *a, **kw: (None,) * 3, self.translator, recognize)
        pool.start()
        self.addCleanup(pool.close)
        self.addCleanup(allow.set)
        pool.service = self.chat
        pool.submit(7, Image.new("RGB", (80, 24)), None, 1, tr.CUSTOM)
        self.assertTrue(entered.wait(2))
        pool.service = self.libre
        allow.set()
        self.assertIsNone(pool.results.get(timeout=3).text)
        done = pool.results.get(timeout=3)
        self.assertEqual((done.text, done.providers), ("已经就绪", (custom.OPENAI,)))
        self.assertEqual([entry[0] for entry in self.calls], ["/v1/chat/completions"])
