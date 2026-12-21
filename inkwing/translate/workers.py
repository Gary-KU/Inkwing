"""Single-owner OCR and bounded translation workers, independent of the UI."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from hashlib import blake2b
from queue import Empty, SimpleQueue
from threading import Condition, Event, Thread, current_thread
from typing import Any

import requests
from PIL import Image

from inkwing.config import settings
from inkwing.translate import custom, glossary, offline, paragraph, refine
from inkwing.translate.quality import technical_english
from inkwing.translate.refine_quality import numbers_match, translation_has_prose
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
    refine: bool = False
    auto_refine: bool = False


@dataclass(frozen=True, slots=True)
class _Refinement:
    task: _Task
    lines: Lines
    local: bool
    fast_done: Event = field(default_factory=Event)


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
    provisional: bool = False
    refined: bool = False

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
        self._refiner = refine.Refiner()
        self.service: custom.Service | None = None
        self._ready = Condition()
        self._closed = False
        self._preparing = False
        self._token: CancellationToken | None = None
        self._pending: _Task | None = None
        self._network: tuple[_Task, Lines] | None = None
        self._ocr: Thread | None = None
        self._refinement: _Refinement | None = None
        self._polisher: Thread | None = None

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
            if engine == tr.AUTO and not any(settings.read_flag(key) for key in (
                settings.OFFLINE_FIRST, settings.AUTO_REFINE, settings.TECH_CUSTOM_FIRST,
            )):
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
        *,
        refine: bool = False,
        live: bool = False,
    ) -> None:
        """Replace the selection or refine its cached OCR without starting another capture."""
        with self._ready:
            if self._closed or self._ocr is None:
                raise RuntimeError("翻译任务池未运行")
            lines = None if data is None else _freeze(data)
            if refine and not lines:
                raise ValueError("Local refinement requires cached OCR")
            self._discard()
            token = CancellationToken()
            self._token = token
            auto = engine == tr.AUTO and not refine and not live
            profile = self.service
            auto_custom = (
                auto and profile is not None and profile.kind in custom.LLM_KINDS
                and settings.read_flag(settings.TECH_CUSTOM_FIRST)
            )
            task = _Task(
                task_id,
                im.copy(),
                lines,
                direction,
                engine,
                token,
                profile if engine == tr.CUSTOM or auto_custom else None,
                self._terms,
                not refine and engine == tr.AUTO and self._offline is not None
                and settings.read_flag(settings.TECH_ONLINE),
                refine,
                auto and settings.read_flag(settings.AUTO_REFINE),
            )
            if refine:
                self._network = task, lines
            else:
                self._pending = task
            self._ready.notify_all()

    def _discard(self) -> None:
        # Called only under the condition lock, also held by every publisher.
        if self._token is not None:
            self._token.cancel()
            self._token = None
            self._refiner.cancel_active()
        self._pending = self._network = self._refinement = None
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
        self._refiner.close()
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
        source = " ".join(text for _, text in lines)
        technical = task.engine in (tr.AUTO, tr.OFFLINE_PACK) and technical_english(source)
        local = task.auto_refine and refine.is_long(lines)
        chosen_llm = task.engine == tr.AUTO and task.service is not None and technical
        if local or chosen_llm:
            self._start_refinement(_Refinement(task, lines, local), technical)
            return
        result = self._result(task, lines, task.engine, technical, local=task.refine)
        if result is not None:
            self._publish(task, result)

    def _start_refinement(self, work: _Refinement, technical: bool) -> None:
        task = work.task
        with self._ready:
            if not task.token.active():
                return
            if self._polisher is None:
                self._polisher = Thread(target=self._refinement_loop, name="translation-refinement", daemon=True)
                self._polisher.start()
            self._refinement = work
            self._ready.notify_all()
        try:
            if self._offline is not None:
                quick = self._result(task, work.lines, tr.OFFLINE_PACK, technical)
                if quick is not None and quick.layers is not None:
                    self._publish(task, replace(quick, provisional=True))
        finally:
            work.fast_done.set()

    def _refinement_loop(self) -> None:
        while True:
            with self._ready:
                self._ready.wait_for(lambda: self._closed or self._refinement is not None)
                if self._closed:
                    return
                work, self._refinement = self._refinement, None
            task = work.task
            result = self._result(
                task, work.lines, task.engine if work.local else tr.CUSTOM,
                False, local=work.local, refine_result=True,
            )
            work.fast_done.wait()
            if result is not None:
                self._publish(task, replace(result, refined=True))
            del work, task, result

    def _result(
        self, task: _Task, lines: Lines, engine: str, technical: bool, *,
        local: bool = False, refine_result: bool = False,
    ) -> WorkerResult | None:
        used = []
        index = task.terms
        _, source_lang, target_lang = OPTIONS[task.direction]
        source = " ".join(s for _, s in lines) if refine_result and not local else ""
        if source and not target_lang:
            target_lang = tr.target_language(source)

        def convert(text: str) -> str:
            if not task.token.active():
                raise InterruptedError
            value, provider = self._translator.translate(
                text,
                source_lang, target_lang, engine,
                task.token.active,
                **({
                    "terms": index,
                    "technical": technical,
                    "allow_tech_online": task.allow_tech_online and engine == tr.AUTO,
                } if index is not None else {}),
                **({"service": task.service, "stream": True} if engine == tr.CUSTOM and refine_result
                   else {"service": task.service} if engine == tr.CUSTOM else {}),
            )
            if provider not in used:
                used.append(provider)
            return value

        try:
            if not task.token.active():
                return None
            if local:
                output = self._refiner.translate(lines, target_lang, index, task.token.active)
                used.append(refine.LABEL)
            else:
                limit = 470 if engine == tr.MEMORY else 1480
                output = paragraph.translate(lines, convert, limit)
            if not task.token.active():
                return None
            text = "\n".join(s for _, s in output)
            if source:
                if not numbers_match(source, text):
                    raise tr.Unavailable("精译改动了数字，已保留当前结果")
                if not translation_has_prose(source, text, target_lang):
                    raise tr.Unavailable("精译可能不完整，已保留当前结果")
            layers = self._projector(task.image, output, source=lines)
            return WorkerResult(task.task_id, layers, text, "", providers=tuple(used))
        except InterruptedError:
            return None
        except tr.Unavailable as exc:
            if task.refine or refine_result:
                return WorkerResult(task.task_id, None, "", str(exc))
            return WorkerResult.service_error(task.task_id, str(exc), exc.retry_after)
        except requests.Timeout:
            return WorkerResult.service_error(task.task_id, "连接超时")
        except requests.RequestException:
            return WorkerResult.service_error(task.task_id, "连接失败")
        except Exception:
            return WorkerResult(task.task_id, None, "", "排版失败")
