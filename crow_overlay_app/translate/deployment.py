"""Ask a local Ollama instance to pull a user-confirmed TranslateGemma model."""

import json
import socket
import threading
from collections.abc import Callable
from contextlib import closing
from http.client import HTTPConnection, HTTPException, HTTPResponse

from crow_overlay_app.config.language import ui
from crow_overlay_app.translate.custom import GEMMA_MODELS
from crow_overlay_app.translate.transport import Unavailable

MODELS: dict[str, str] = dict(zip(GEMMA_MODELS, ("3.3 GB", "8.1 GB", "17 GB"), strict=True))
DOWNLOAD_URL = "https://ollama.com/download/windows"
LICENSE_URL = "https://ai.google.dev/gemma/terms"

_MAX_LINE = 16 * 1024
_FAILURE = ui("模型下载失败，请检查网络和可用磁盘空间")
_BAD_REPLY = ui("Ollama 返回的下载状态无效")


def _message(status: str, event: dict) -> str:
    # Ollama reports each layer separately. A layer reaching 100% is not success.
    if status == "pulling manifest":
        return ui("正在读取模型清单")
    if status.startswith("verifying"):
        return ui("正在校验模型")
    if status in ("writing manifest", "removing any unused layers"):
        return ui("正在保存模型")
    total, done = event.get("total"), event.get("completed", 0)
    if type(total) is int and type(done) is int and 0 <= done <= total and total > 0:
        return ui("正在下载当前文件 · {0}%", 100 * done // total)
    return ui("正在下载模型")


def _read(response: HTTPResponse, progress: Callable[[str], None], cancel: threading.Event) -> None:
    if response.status != 200:
        raise Unavailable(_FAILURE)
    previous = None
    while not cancel.is_set():
        line = response.readline(_MAX_LINE + 1)
        if cancel.is_set():
            break
        if not line:
            raise Unavailable(ui("模型下载中断，请重试"))
        if len(line) > _MAX_LINE:
            raise Unavailable(_BAD_REPLY)
        if not line.strip():
            continue
        event = json.loads(line.decode("utf-8"))
        if not isinstance(event, dict):
            raise Unavailable(_BAD_REPLY)
        if "error" in event:
            raise Unavailable(_FAILURE)
        status = event.get("status")
        if not isinstance(status, str) or not status.strip():
            raise Unavailable(_BAD_REPLY)
        if status == "success":
            return
        message = _message(status, event)
        if message != previous:
            progress(message)
            previous = message
    raise InterruptedError


def pull(model: str, progress: Callable[[str], None], cancel: threading.Event) -> None:
    """Download through loopback only. Closing our request never deletes a model."""
    if cancel.is_set():
        raise InterruptedError
    if type(model) is not str or model not in GEMMA_MODELS:
        raise Unavailable(ui("请选择支持的 TranslateGemma 模型"))

    # A direct connection bypasses system proxies, credentials and redirect handling.
    with closing(HTTPConnection("127.0.0.1", 11434, timeout=3)) as connection:
        try:
            connection.connect()
            sock = connection.sock
            sock.settimeout(90)
            finished = threading.Event()

            def interrupt() -> None:
                # Wake a blocked read even when Ollama stops sending status events.
                while not finished.wait(0.1):
                    if cancel.is_set():
                        try:
                            sock.shutdown(socket.SHUT_RDWR)
                        except OSError:
                            pass
                        return

            watcher = threading.Thread(target=interrupt, daemon=True, name="crow-pull-cancel")
            watcher.start()
            try:
                if cancel.is_set():
                    raise InterruptedError
                connection.request(
                    "POST",
                    "/api/pull",
                    body=json.dumps({"model": model, "stream": True}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                with connection.getresponse() as response:
                    _read(response, progress, cancel)
            finally:
                finished.set()
                watcher.join()
        except (ValueError, RecursionError):
            raise Unavailable(_BAD_REPLY) from None
        except TimeoutError:
            raise Unavailable(ui("Ollama 下载超时，请检查网络后重试")) from None
        except (OSError, HTTPException):
            raise Unavailable(ui("无法连接本机 Ollama，请确认服务已启动")) from None
        finally:
            if cancel.is_set():
                raise InterruptedError from None
