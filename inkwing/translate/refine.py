"""One cancellable, local-only HY-MT session over an owned loopback process."""

import atexit
import json
import os
import re
import secrets
import socket
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from inkwing.translate import custom, paragraph, refine_pack
from inkwing.translate.engine import chunks
from inkwing.translate.refine_quality import revise
from inkwing.translate.terms import TermIndex
from inkwing.translate.transport import Unavailable

LABEL = "本机长文精译"
_ALIAS = "inkwing-hy-mt"
_MAX_BYTES = 14_000
_CONTEXT_BYTES = 2200
_IDLE_SECONDS = 180.0


def is_long(lines: Sequence[paragraph.Line]) -> bool:
    """Use the optional route for substantial prose, not labels or brief selections."""
    text = " ".join(line for _, line in lines)
    if len(text) < 110:
        return False
    return len(re.findall(r"[一-鿿]", text)) >= 110 or len(re.findall(r"[A-Za-z]{2,}", text)) >= 55


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def _request(port: int, key: str, path: str, timeout: float, body: dict | None = None) -> dict:
    # HTTPConnection connects directly to this literal address. It has no proxy
    # discovery, redirects, DNS lookup for the model, or remote fallback.
    client = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        headers = {"Authorization": "Bearer " + key}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, ensure_ascii=False).encode("utf8")
        client.request("GET" if body is None else "POST", path, data, headers)
        response = client.getresponse()
        if response.status != 200:
            raise OSError("Local inference endpoint not ready")
        data = response.read(256 * 1024 + 1)
        if len(data) > 256 * 1024:
            raise ValueError("Local inference response too large")
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ValueError("Expected a local result object")
        return result
    finally:
        client.close()


@dataclass(slots=True)
class _Runtime:
    root: Path
    process: subprocess.Popen
    port: int
    key: str = field(repr=False)
    ready: bool = False
    busy: bool = True


class Refiner:
    """Keep one owned runtime warm between successful requests for a bounded idle period."""

    def __init__(self, root: Path | None = None, *, idle_seconds: float = _IDLE_SECONDS) -> None:
        self.root = root
        self._idle_seconds = max(0, idle_seconds)
        self._lock = threading.Lock()
        self._runtime: _Runtime | None = None
        self._timer: threading.Timer | None = None
        self._closed = False
        self._registered = False

    def _stop_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    @staticmethod
    def _terminate(process: subprocess.Popen) -> None:
        try:
            process.terminate()
        except OSError:
            pass

    @staticmethod
    def _wait(process: subprocess.Popen) -> None:
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                process.kill()
            except OSError:
                pass
            process.wait()

    def _detach(self) -> _Runtime | None:
        """Detach under the lock, leaving any active lease responsible for waiting."""
        self._stop_timer()
        runtime, self._runtime = self._runtime, None
        if runtime is not None:
            self._terminate(runtime.process)
        return runtime

    def cancel_active(self) -> None:
        """Interrupt an active inference without evicting a healthy idle runtime."""
        with self._lock:
            if self._runtime is not None and self._runtime.busy:
                self._detach()

    def cancel(self) -> None:
        with self._lock:
            runtime = self._detach()
        if runtime is not None and not runtime.busy:
            self._wait(runtime.process)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            runtime = self._detach()
            if self._registered:
                atexit.unregister(self.close)
                self._registered = False
        if runtime is not None:
            self._wait(runtime.process)

    def _acquire(self, root: Path, active: Callable[[], bool]) -> _Runtime:
        with self._lock:
            if self._closed or not active():
                raise InterruptedError
            runtime = self._runtime
            if runtime is not None and runtime.root == root and not runtime.busy and runtime.process.poll() is None:
                self._stop_timer()
                runtime.busy = True
                return runtime
            previous = self._detach()
            if previous is not None and not previous.busy:
                # A stopped idle child has no owning request to wait for it.
                self._wait(previous.process)
            port, key = _free_port(), secrets.token_urlsafe(24)
            threads = min(6, max(2, (os.cpu_count() or 4) // 2))
            # The verified bundled runtime is CPU-only. For GPU inference select an
            # independently managed Ollama or OpenAI-compatible loopback service.
            args = [
                str(root / "llama-server.exe"), "-m", str(root / "model.gguf"),
                "--host", "127.0.0.1", "--port", str(port), "--api-key", key, "--alias", _ALIAS,
                "--no-webui", "--ctx-size", "4096", "--parallel", "1", "-ngl", "0",
                "-t", str(threads),
            ]
            env = {
                k: v for k, v in os.environ.items()
                if not k.upper().startswith(("LLAMA_", "HF_", "HUGGING_FACE_"))
            }
            process = subprocess.Popen(
                args, cwd=root, env=env,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            runtime = _Runtime(root, process, port, key)
            self._runtime = runtime
            if not self._registered:
                atexit.register(self.close)
                self._registered = True
            return runtime

    def _release(self, runtime: _Runtime, keep: bool) -> None:
        def expire() -> None:
            with self._lock:
                if self._timer is not timer or self._runtime is not runtime:
                    return
                self._detach()
            self._wait(runtime.process)

        with self._lock:
            if self._runtime is runtime:
                if keep and self._idle_seconds and runtime.process.poll() is None:
                    runtime.busy = False
                    timer = threading.Timer(self._idle_seconds, expire)
                    timer.daemon = True
                    self._timer = timer
                    timer.start()
                    return
                self._detach()
        self._wait(runtime.process)

    @contextmanager
    def _session(
        self, root: Path, active: Callable[[], bool]
    ) -> Iterator[Callable[[str, str, tuple[tuple[str, str], ...], bool], str]]:
        runtime = self._acquire(root, active)
        port, key = runtime.port, runtime.key
        keep = False
        try:
            started = time.monotonic()
            if not runtime.ready:
                while active() and time.monotonic() - started < 25:
                    if runtime.process.poll() is not None:
                        raise Unavailable("无法启动本机精译引擎")
                    try:
                        models = _request(port, key, "/v1/models", 0.5).get("data", [])
                        if any(isinstance(m, dict) and m.get("id") == _ALIAS for m in models):
                            health = _request(port, key, "/health", 0.5)
                            if health.get("status") == "ok":
                                runtime.ready = True
                                break
                    except (OSError, HTTPException, ValueError):
                        pass
                    time.sleep(0.12)
                else:
                    if not active():
                        raise InterruptedError
                    raise Unavailable("本机精译启动超时")

            def infer(text: str, target: str, glossary: tuple[tuple[str, str], ...], recheck: bool) -> str:
                if not active():
                    raise InterruptedError
                timeout = min(48, 125 - (time.monotonic() - started))
                if timeout <= 0:
                    raise Unavailable("本机精译超时，已保留当前结果")
                language = "简体中文" if target == "zh-CN" else "英文"
                instructions = (
                    "保持原意、否定、因果、技术名称和单位。保持每个数字与原文中对应的对象、"
                    "轮次或比较关系，所有数字沿用原文的阿拉伯数字写法。"
                )
                if recheck:
                    instructions += "逐句翻译，逐一核对数字、百分比、比例、版本号与单位，避免省略。"
                instructions += custom.glossary_hint(glossary)
                prompt = f"{instructions}\n将以下文本翻译为{language}，只输出译文，不要输出前面的要求。\n\n{text}"
                body = {
                    "model": _ALIAS, "messages": [{"role": "user", "content": prompt}],
                    "stream": False, "temperature": 0, "max_tokens": 1200, "cache_prompt": False,
                }
                try:
                    result = _request(port, key, "/v1/chat/completions", timeout, body)
                    choice = result["choices"][0]
                    reply = choice["message"]["content"]
                    if choice.get("finish_reason") != "stop" or not isinstance(reply, str):
                        raise Unavailable("精译可能不完整，已保留当前结果")
                except TimeoutError:
                    if not active():
                        raise InterruptedError from None
                    raise Unavailable("本机精译超时，已保留当前结果") from None
                except (OSError, HTTPException, ValueError, KeyError, TypeError, IndexError):
                    if not active():
                        raise InterruptedError from None
                    raise Unavailable("无法完成本机精译，已保留当前结果") from None
                if not active():
                    raise InterruptedError
                return reply

            yield infer
            keep = active()
        finally:
            self._release(runtime, keep)

    def translate(
        self, lines: Sequence[paragraph.Line], target: str, terms: TermIndex | None,
        active: Callable[[], bool],
    ) -> list[paragraph.Line]:
        if not active():
            raise InterruptedError
        try:
            root = self.root if self.root is not None else refine_pack.folder()
            if not refine_pack.installed(root):
                raise Unavailable("请下载本机精译模型")
            blocks = paragraph.paragraphs(lines)
            source = " ".join(text for _, text in blocks)
            if not source or len(source.encode()) > _MAX_BYTES:
                raise Unavailable("精译选区过长，请缩短后重试")
            if not target:
                han = sum("\u4e00" <= char <= "\u9fff" for char in source)
                latin = sum(char.isascii() and char.isalpha() for char in source)
                target = "en" if han > latin else "zh-CN"
            output = []
            with self._session(root, active) as infer:
                for box, text in blocks:
                    parts = [revise(part.strip(), target, terms, infer)
                             for part in chunks(text, _CONTEXT_BYTES) if part.strip()]
                    output.append((box, " ".join(parts) if target == "en" else "".join(parts)))
            return output
        except InterruptedError:
            raise
        except OSError:
            raise Unavailable("无法启动本机精译引擎") from None
