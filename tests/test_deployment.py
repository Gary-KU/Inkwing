"""Ollama model management, with all socket activity replaced by mocks."""

import io
import json
import socket
import threading
from unittest import TestCase
from unittest.mock import Mock, patch

from crow_overlay_app.translate import deployment
from crow_overlay_app.translate.transport import Unavailable


class PullTests(TestCase):
    def setUp(self):
        self.open = self.enterContext(patch.object(deployment, "HTTPConnection", autospec=True))
        self.connection = self.open.return_value
        self.connection.sock = Mock(spec=socket.socket)
        self.cancel = threading.Event()
        self.messages = []

    def stream(self, body: bytes, status: int = 200):
        self.response = io.BytesIO(body)
        self.response.status = status
        self.connection.getresponse.return_value = self.response

    def pull(self):
        return deployment.pull("translategemma:4b", self.messages.append, self.cancel)

    def test_only_known_models_can_start_a_download(self):
        self.assertEqual(
            deployment.MODELS,
            {
                "translategemma:4b": "3.3 GB",
                "translategemma:12b": "8.1 GB",
                "translategemma:27b": "17 GB",
            },
        )
        for model in ("", "translategemma:latest", "host/translategemma:4b", "translategemma:4b "):
            with self.subTest(model=model), self.assertRaises(Unavailable):
                deployment.pull(model, self.messages.append, self.cancel)
        self.open.assert_not_called()

    def test_direct_request_and_safe_per_file_progress(self):
        self.stream(
            b'{"status":"pulling manifest"}\n\n'
            b'{"status":"pulling SECRET","total":200,"completed":50}\r\n'
            b'{"status":"pulling SECRET","total":200,"completed":51}\n'
            b'{"status":"verifying sha256 digest"}\n'
            b'{"status":"writing manifest"}\n'
            b'{"status":"success"}'
        )
        self.assertIsNone(self.pull())
        self.open.assert_called_once_with("127.0.0.1", 11434, timeout=3)
        self.connection.sock.settimeout.assert_called_once_with(90)
        request = self.connection.request.call_args
        self.assertEqual(request.args, ("POST", "/api/pull"))
        self.assertEqual(request.kwargs["headers"], {"Content-Type": "application/json"})
        self.assertEqual(
            json.loads(request.kwargs["body"]), {"model": "translategemma:4b", "stream": True}
        )
        self.assertEqual(
            self.messages,
            [
                "正在读取模型清单",
                "正在下载当前文件 · 25%",
                "正在校验模型",
                "正在保存模型",
            ],
        )
        self.assertTrue(self.response.closed)
        self.connection.close.assert_called_once()

    def test_non_200_including_redirects_never_retries_or_reads_body(self):
        for status in (302, 307, 401, 500):
            self.connection.reset_mock()
            self.stream(b'{"status":"success"}', status)
            self.response.readline = Mock(side_effect=AssertionError)
            with self.subTest(status=status), self.assertRaises(Unavailable):
                self.pull()
            self.response.readline.assert_not_called()
            self.connection.request.assert_called_once()
            self.assertTrue(self.response.closed)

    def test_invalid_incomplete_and_error_events_do_not_expose_contents(self):
        for body in (
            b"",
            b"SECRET not JSON",
            b"\xff",
            b"[]",
            b'{"status":false}',
            b'{"status":"pulling SECRET","total":1,"completed":1}\n',
            b'{"status":"pulling SECRET"}\n{"error":"SECRET"}\n{"status":"success"}',
            b'{"status":"success","error":"SECRET"}',
        ):
            self.stream(body)
            with self.subTest(body=body), self.assertRaises(Unavailable) as error:
                self.pull()
            self.assertNotIn("SECRET", str(error.exception))
            self.assertNotIn("SECRET", "".join(self.messages))
            self.assertTrue(self.response.closed)

    def test_limits_line_before_parsing(self):
        self.stream(b'{"status":"success","ignored":"' + b"x" * 65536 + b'"}\n')
        self.response.readline = Mock(wraps=self.response.readline)
        with self.assertRaises(Unavailable):
            self.pull()
        self.response.readline.assert_called_once_with(deployment._MAX_LINE + 1)

    def test_connect_errors_are_sanitized(self):
        for exc in (ConnectionRefusedError("SECRET"), TimeoutError("SECRET")):
            self.connection.connect.side_effect = exc
            with self.subTest(exc=exc), self.assertRaises(Unavailable) as error:
                self.pull()
            self.assertNotIn("SECRET", str(error.exception))
        self.connection.request.assert_not_called()

    def test_pre_cancelled_download_does_not_open_connection(self):
        self.cancel.set()
        with self.assertRaises(InterruptedError):
            self.pull()
        self.open.assert_not_called()

    def test_cancel_between_events_does_not_consume_success_or_delete_model(self):
        self.stream(b'{"status":"pulling manifest"}\n{"status":"success"}\n')
        self.response.readline = Mock(wraps=self.response.readline)
        with self.assertRaises(InterruptedError):
            deployment.pull("translategemma:12b", lambda _: self.cancel.set(), self.cancel)
        self.response.readline.assert_called_once()
        self.connection.request.assert_called_once()
        self.assertTrue(self.response.closed)

    def test_cancellation_interrupts_a_stalled_read(self):
        self.stream(b"")
        shutdown = threading.Event()
        self.connection.sock.shutdown.side_effect = lambda _: shutdown.set()

        def stalled(_):
            self.cancel.set()
            self.assertTrue(shutdown.wait(2))
            raise OSError("SECRET")

        self.response.readline = stalled
        with self.assertRaises(InterruptedError):
            self.pull()
        self.connection.sock.shutdown.assert_called_once_with(socket.SHUT_RDWR)
        self.connection.close.assert_called_once()
        self.assertTrue(self.response.closed)
