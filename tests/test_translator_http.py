"""End-to-end HTTP checks with an ephemeral loopback translator, never a public service."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import TestCase
from unittest.mock import patch

from crow_overlay_app.translate import custom
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate.workers import WorkerPool
from PIL import Image


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, self.headers.get("Authorization"), data))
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
