"""Single-owner OCR and bounded translation workers, independent of the UI."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from hashlib import blake2b
from queue import Empty, SimpleQueue
from threading import Condition, Event, Thread, current_thread
from typing import Any

import requests
from PIL import Image

from inkwing.config import settings
from inkwing.translate import custom, glossary, offline, paragraph
from inkwing.translate.quality import technical_english
from inkwing.translate.terms import TermIndex
from inkwing.translate import engine as tr

OPTIONS = (
    ("中英互译", "auto", ""),
    ("英文 → 中文", "en", "zh-CN"),
    ("中文 → 英文", "zh-CN", "en"),
    ("自动 → 中文", "auto", "zh-CN"),
    ("自动 → 英文", "auto", "en"),
)
Line = tuple[tuple[int, int, int, int], str]
Lines = tuple[Line, ...]


@dataclass(frozen=True, slots=True)
class CancellationToken:
    """A superseded selection can never become active again, even with the same ID."""

    _stop: Event = field(default_factory=Event)

    def cancel(self) -> None:
        self._stop.set()

    def active(self) -> bool:
        return not self._stop.is_set()


@dataclass(frozen=True, slots=True)
class _Task:
    task_id: int
    image: Image.Image
    data: Lines | None
    direction: int
    engine: str
    token: CancellationToken
    service: custom.Service | None = None
    terms: TermIndex | None = None
    allow_tech_online: bool = False


@dataclass(frozen=True, slots=True)
class WorkerResult:
    """None text marks the OCR preview. Final results carry text or an error note."""

    task_id: int
    layers: Any
    text: str | None
    note: str
    original: str = ""
    cached: tuple[Image.Image, Lines] | None = None
    providers: tuple[str, ...] = ()
    retry_after: float = 0.0

    @classmethod
    def service_error(
        cls, task_id: int, reason: str, retry_after: float | None = None
    ) -> "WorkerResult":
        """Keep the cause separate from the UI's retry guidance."""
        reason = reason.removesuffix("，请稍后重试") or "服务暂不可用"
        if retry_after is None:
            retry_after = 60.0 if "限流" in reason or "额度" in reason else 6.0
        return cls(task_id, None, "", reason, retry_after=max(0.1, retry_after))


def _freeze(lines: Iterable[Line]) -> Lines:
    return tuple((tuple(rect), text) for rect, text in lines)


class WorkerPool:
    """Keep only the newest pending selection at each stage. Never wait for HTTP on exit."""

    def __init__(
        self,
        projector: Callable[..., Any],
        translator: tr.Translator | None = None,
        recognize: Callable[[Image.Image], Iterable[Line]] | None = None,
    ) -> None:
        self.results: SimpleQueue[WorkerResult] = SimpleQueue()
        self._projector = projector
        self._offline = (
            offline.OfflineClient() if translator is None and offline.installed() else None
        )
        self._translator = (
            translator if translator is not None else tr.Translator(offline=self._offline)
        )
        self.glossary = glossary.load() if translator is None else glossary.State((), frozenset(), ())
        self._terms = TermIndex(self.glossary.active()) if translator is None else None
        self._recognize = recognize
        self.service: custom.Service | None = None
        self._ready = Condition()
        self._closed = False
        self._preparing = False
        self._token: CancellationToken | None = None
        self._pending: _Task | None = None
        self._network: tuple[_Task, Lines] | None = None
        self._ocr: Thread | None = None

    def set_glossary(self, state: glossary.State) -> None:
        """Replace the immutable index for future selections on the owner thread."""
        self._terms = TermIndex(state.active())
        self.glossary = state

    def start(self) -> None:
        """Start explicitly. Two sockets allow a replacement while one request times out."""
        with self._ready:
            if self._closed:
                raise RuntimeError("翻译任务池已关闭")
            if self._ocr is not None:
                return
            self._ocr = Thread(target=self._ocr_loop, name="translation-ocr", daemon=True)
            self._ocr.start()
            for index in range(2):
                Thread(target=self._network_loop, name=f"translation-{index}", daemon=True).start()

    def prepare_translation(self, engine: str) -> None:
        """Overlap first model load with picking, without capturing or sending text."""
        if self._offline is None or self._preparing or engine not in (tr.AUTO, tr.OFFLINE_PACK):
            return

        def warm() -> None:
            if engine == tr.AUTO and not settings.read_flag(settings.OFFLINE_FIRST):
                self._preparing = False
                return
            try:
                self._offline.translate("Ready", "en_zh", lambda: not self._closed)
            except (InterruptedError, tr.Unavailable):
                # Actual submissions will report an error or use the approved fallback.
                pass

        self._preparing = True
        Thread(target=warm, name="crow-offline-warmup", daemon=True).start()

    def submit(
        self,
        task_id: int,
        im: Image.Image,
        data: Iterable[Line] | None,
        direction: int,
        engine: str,
    ) -> None:
        """Replace the previous selection, optionally using its recognized lines."""
        with self._ready:
            if self._closed or self._ocr is None:
                raise RuntimeError("翻译任务池未运行")
            self._discard()
            token = CancellationToken()
            self._token = token
            lines = None if data is None else _freeze(data)
            self._pending = _Task(
                task_id,
                im.copy(),
                lines,
                direction,
                engine,
                token,
                self.service if engine == tr.CUSTOM else None,
                self._terms,
                engine == tr.AUTO and self._offline is not None and settings.read_flag(settings.TECH_ONLINE),
            )
            self._ready.notify_all()

    def _discard(self) -> None:
        # Called only under the condition lock, also held by every publisher.
        if self._token is not None:
            self._token.cancel()
            self._token = None
        self._pending = self._network = None
        while True:
            try:
                self.results.get_nowait()
            except Empty:
                break

    def cancel(self) -> None:
        """Invalidate even an in-flight response from an uninterruptible HTTP call."""
        with self._ready:
            self._discard()

    def close(self) -> None:
        """Stop accepting work. Native cleanup stays on the owning OCR thread."""
        with self._ready:
            if self._closed:
                return
            self._closed = True
            self._discard()
            self._ready.notify_all()
        if self._offline is not None:
            self._offline.close()
        if self._ocr is not None and self._ocr is not current_thread():
            self._ocr.join(timeout=0.25)

    def _publish(self, task: _Task, result: WorkerResult) -> None:
        with self._ready:
            if task.token.active():
                self.results.put(result)

    def _ocr_loop(self) -> None:
        if self._recognize is not None:
            self._recognition_loop(self._recognize)
            return

        from inkwing.ocr.tesseract import shutdown
        from inkwing.ocr.translation import prepare, read

        try:
            try:
                prepare()
            except (OSError, RuntimeError):
                # Lazy initialization in read() can retry after failed warm-up.
                pass
            self._recognition_loop(read)
        finally:
            shutdown()

    def _recognition_loop(self, recognize: Callable[[Image.Image], Iterable[Line]]) -> None:
        previous = None
        recognized = ()
        while True:
            with self._ready:
                self._ready.wait_for(lambda: self._closed or self._pending is not None)
                if self._closed:
                    return
                task, self._pending = self._pending, None
            try:
                lines = task.data
                if lines is None:
                    image = task.image
                    stamp = (
                        image.size,
                        image.mode,
                        blake2b(image.tobytes(), digest_size=16).digest(),
                    )
                    if not task.token.active():
                        continue
                    if stamp != previous or not recognized:
                        recognized = _freeze(recognize(image))
                        previous = stamp
                    lines = recognized
                if not lines:
                    self._publish(task, WorkerResult(task.task_id, None, "", "没看清，再框大点"))
                    continue
                preview = WorkerResult(
                    task.task_id,
                    None,
                    None,
                    "翻译中…",
                    "\n".join(s for _, s in lines),
                    (task.image, lines),
                )
                with self._ready:
                    if task.token.active():
                        self.results.put(preview)
                        if task.engine == tr.OCR_ONLY:
                            # Do not wait for a free HTTP worker to display an OCR snapshot.
                            self.results.put(
                                WorkerResult(task.task_id, (None, None, None), preview.original, "")
                            )
                        else:
                            self._network = task, lines
                            self._ready.notify_all()
            except Exception:
                self._publish(task, WorkerResult(task.task_id, None, "", "识别失败"))
            finally:
                task = image = preview = lines = None

    def _network_loop(self) -> None:
        while True:
            with self._ready:
                self._ready.wait_for(lambda: self._closed or self._network is not None)
                if self._closed:
                    return
                task, lines = self._network
                self._network = None
            self._translate(task, lines)
            del task, lines

    def _translate(self, task: _Task, lines: Lines) -> None:
        used = []
        # Snapshot once per selection. The last short batch belongs to the same article.
        index = task.terms
        technical = task.engine in (tr.AUTO, tr.OFFLINE_PACK) and technical_english(
            " ".join(t for _, t in lines)
        )

        def convert(text: str) -> str:
            if not task.token.active():
                raise InterruptedError
            value, provider = self._translator.translate(
                text,
                *OPTIONS[task.direction][1:],
                task.engine,
                task.token.active,
                **({
                    "terms": index,
                    "technical": technical,
                    "allow_tech_online": task.allow_tech_online,
                } if index is not None else {}),
                **({"service": task.service} if task.engine == tr.CUSTOM else {}),
            )
            if provider not in used:
                used.append(provider)
            return value

        try:
            limit = 470 if task.engine == tr.MEMORY else 1480
            output = paragraph.translate(lines, convert, limit)
            if not task.token.active():
                return
            layers = self._projector(task.image, output, source=lines)
            text = "\n".join(s for _, s in output)
            result = WorkerResult(task.task_id, layers, text, "", providers=tuple(used))
        except InterruptedError:
            return
        except tr.Unavailable as exc:
            result = WorkerResult.service_error(task.task_id, str(exc), exc.retry_after)
        except requests.Timeout:
            result = WorkerResult.service_error(task.task_id, "连接超时")
        except requests.RequestException:
            result = WorkerResult.service_error(task.task_id, "连接失败")
        except Exception:
            result = WorkerResult(task.task_id, None, "", "排版失败")
        self._publish(task, result)
