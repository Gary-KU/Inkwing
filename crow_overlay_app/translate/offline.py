"""Private pipes to the optional CPU translation pack. Never start on import."""

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from queue import Empty, Queue
from threading import Lock, Thread
from time import monotonic

from crow_overlay_app.paths import ROOT
from crow_overlay_app.translate.transport import Unavailable


def executable() -> Path:
    root = Path(sys.executable).parent if getattr(sys, "frozen", False) else ROOT
    return root / "offline" / "CrowOffline.exe"


def installed() -> bool:
    tool = executable()
    return tool.is_file() and all(
        (tool.parent / "models" / pair / item).is_file()
        for pair in ("en_zh", "zh_en")
        for item in ("model/model.bin", "sentencepiece.model")
    )


def language_pair(text: str, source: str, target: str) -> str | None:
    """Only send likely English / simplified Chinese to the two local models."""
    if re.search(r"[\u3040-\u30ff\uac00-\ud7af\u0400-\u052f\u0600-\u06ff]", text):
        return None
    if target == "zh-CN" and source in ("auto", "en") and re.search("[A-Za-z]", text):
        return "en_zh"
    if target == "en" and source in ("auto", "zh-CN") and re.search("[一-鿿]", text):
        return "zh_en"
    return None


class OfflineClient:
    """Own one warm model process. A stopped ticket must never read the next reply."""

    def __init__(self):
        self._process: subprocess.Popen | None = None
        self._lock = Lock()

    def _start(self) -> subprocess.Popen:
        if self._process is None or self._process.poll() is not None:
            tool = executable()
            self._process = subprocess.Popen(
                [str(tool)],
                cwd=tool.parent,
                env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        return self._process

    @staticmethod
    def _exchange(process: subprocess.Popen, payload: bytes, reply: Queue[bytes]) -> None:
        try:
            process.stdin.write(payload)
            process.stdin.flush()
            line = process.stdout.readline(1024 * 1024)
        except (OSError, ValueError):
            line = b""
        reply.put(line)

    def _stop(self) -> None:
        proc, self._process = self._process, None
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=0.2)
                proc.stdin.close()
                proc.stdout.close()
            except (OSError, subprocess.TimeoutExpired):
                pass

    def close(self) -> None:
        # The active request checks its cancelled token and stops its own child.
        if self._lock.acquire(blocking=False):
            try:
                self._stop()
            finally:
                self._lock.release()

    def translate(self, text: str, pair: str, active: Callable[[], bool]) -> str:
        payload = json.dumps({"pair": pair, "text": text}, ensure_ascii=False).encode() + b"\n"
        reply: Queue[bytes] = Queue(maxsize=1)
        with self._lock:
            if not active():
                raise InterruptedError
            try:
                process = self._start()
                # Only the pipe exchange can block. No Tk object or screen image crosses it.
                Thread(
                    target=self._exchange,
                    args=(process, payload, reply),
                    daemon=True,
                    name="crow-local-pipe",
                ).start()
                deadline = monotonic() + 4.0 + min(8, len(text) / 1000)
                while active():
                    try:
                        line = reply.get(timeout=0.08)
                        break
                    except Empty:
                        if monotonic() >= deadline:
                            self._stop()
                            raise Unavailable("本机翻译超时") from None
                else:
                    self._stop()
                    raise InterruptedError
                if not active():
                    raise InterruptedError
                result = json.loads(line)
            except InterruptedError:
                raise
            except (OSError, ValueError, RuntimeError):
                self._stop()
                raise Unavailable("离线模型不可用") from None
        value = result.get("text") if isinstance(result, dict) else None
        if not isinstance(value, str) or not value.strip():
            raise Unavailable("本机未能翻译")
        return value.strip()
