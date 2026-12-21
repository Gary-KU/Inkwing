"""Schedule capture, cache reuse and worker delivery on the Tk thread."""

import time
import tkinter as tk
from typing import Protocol

from PIL import ImageChops

from inkwing.config import view_modes
from inkwing.config.language import status_label, ui
from inkwing.platform import win32
from inkwing.translate import engine as tr
from inkwing.translate.session import TranslationSession
from inkwing.translate.workers import WorkerPool
from inkwing.ui.overlay.card import ResultCardView
from inkwing.ui.overlay.surface import OverlaySurface
from inkwing.ui.overlay.toolbar import ToolbarView

RESULT_MS = 25


class FlowOutput(Protocol):
    def current_translation(self) -> bool: ...
    def stop(self, *, keep_settings: bool = False) -> None: ...
    def paint(self, msg: str | None = None) -> None: ...
    def display(self) -> None: ...
    def wait_view(self) -> None: ...
    def refine_feedback(self, note: str) -> None: ...
    def scroll_feedback(self) -> None: ...
    def show_failure(self, note: str) -> None: ...
    def lift_menu(self) -> None: ...
    def on_result(self, text: str, note: str) -> None: ...


class TranslationFlow:
    """Keep retries and worker results scoped to the current session epoch."""

    def __init__(
        self,
        root: tk.Tk,
        session: TranslationSession,
        workers: WorkerPool,
        surface: OverlaySurface,
        toolbar: ToolbarView,
        card: ResultCardView,
        actions: FlowOutput,
    ) -> None:
        self.root = root
        self.session = session
        self.workers = workers
        self.surface = surface
        self.toolbar = toolbar
        self.card = card
        self.actions = actions
        self.retry_at = 0.0
        self._result_timer: str | None = None

    @property
    def polling(self) -> bool:
        return self._result_timer is not None

    def invalidate(self) -> None:
        """Cancel both queued work and results that have already reached Tk."""
        self.retry_at = 0.0
        self.session.advance()
        self.session.refining = False
        self.workers.cancel()

    def activate_engine(self, name: str) -> None:
        """Change the selected destination and supersede any previous request."""
        self.session.engine = name
        self.session.providers = ()
        self.session.ocr_card = False
        self.session.refined = False
        self.card.set_engine(name)
        if self.session.phase == "run":
            if self.session.cached:
                self.choose(self.session.direction)
            else:
                self.invalidate()
                self.session.last = None
                self.session.layers = None
                self.session.answer = ""
                self.actions.wait_view()
                self.actions.paint("读字中…")
                self.scan(self.session.epoch)

    def choose(self, index: int) -> None:
        """Translate the cached OCR lines again in a new direction."""
        self.session.direction = index
        self.actions.paint()
        if self.session.phase != "run" or not self.session.cached:
            return
        if not self.actions.current_translation():
            self.actions.stop(keep_settings=True)
            return
        self.invalidate()
        self.session.busy = True
        self.session.answer = ""
        self.session.providers = ()
        self.session.refined = False
        self.session.show = True
        self.session.started = time.perf_counter()
        self.session.layers = None
        self.actions.wait_view()
        self.workers.submit(
            self.session.epoch, *self.session.cached, self.session.direction, self.session.engine,
            live=self.session.live,
        )
        self.actions.paint("读字中…" if self.session.engine == tr.OCR_ONLY else "翻译中…")
        if self.session.view_mode == view_modes.DUAL and self.pending_note():
            self.actions.display()

    def refine(self) -> None:
        """Refine the current snapshot once, preserving the available result until success."""
        if self.session.phase != "run" or self.session.cached is None:
            return
        if not self.actions.current_translation():
            self.actions.stop(keep_settings=True)
            return
        if self.session.refining:
            self.invalidate()
            self.actions.refine_feedback("已停止本机精译")
            self.actions.paint()
            if self.session.live and not self.session.paused:
                self.root.after(430, self.scan, self.session.epoch)
            return
        self.invalidate()
        self.session.refining = self.session.busy = True
        self.session.started = time.perf_counter()
        self.workers.submit(
            self.session.epoch, *self.session.cached, self.session.direction,
            self.session.engine, refine=True,
        )
        self.actions.paint()
        self.actions.refine_feedback("正在本机精译…")

    def source_scrolled(self) -> None:
        """A result can remain readable while its old pixel coordinates become invalid."""
        self.session.source_moved = True
        if self.session.live and not self.session.paused:
            self.invalidate()
            self.session.last = self.session.cached = None
            self.session.layers = None
            self.session.answer = self.session.original = ""
            self.session.providers = ()
            self.session.refined = False
            self.actions.wait_view()
            self.actions.paint("读字中…")
            self.root.after(220, self.scan, self.session.epoch)
        elif not self.card.visible():
            self.surface.hide_layer()
            self.actions.display()
            self.actions.scroll_feedback()

    def _panel_blocks_scan(self, token: int, region: win32.Rect) -> bool:
        if self.session.live and win32.panel_overlaps(region):
            self.root.after(650, self.scan, token)
            return True
        return False

    def scan(self, token: int) -> None:
        """Capture the current selection unless a newer request has replaced it."""
        if (
            token != self.session.epoch
            or not self.session.region
            or self.session.paused
            or self.session.busy
        ):
            return
        if not self.actions.current_translation():
            self.actions.stop(keep_settings=True)
            return
        if self.surface.resizing:
            self.root.after(150, self.scan, token)
            return
        try:
            region = self.session.region
            if self._panel_blocks_scan(token, region):
                return
            image = self.surface.grab_source(region)
            if not self.actions.current_translation():
                self.actions.stop(keep_settings=True)
                return
            # Code Reader can open or move a window in the other process during the grab.
            if self._panel_blocks_scan(token, region):
                return
            thumbnail = image.convert("L")
            thumbnail.thumbnail((640, 400))
            unchanged = (
                self.session.last is not None
                and ImageChops.difference(thumbnail, self.session.last).getextrema()[1] < 22
            )
            if unchanged:
                # Retry the same frame quietly. Changed content can still hit a local
                # translation or an unblocked provider during a service cooldown.
                if not self.retry_at or time.monotonic() < self.retry_at:
                    if self.session.live:
                        self.root.after(1500 if self.retry_at else 650, self.scan, token)
                    return
            else:
                self.retry_at = 0.0
                # The worker has not supplied OCR for this frame yet. An engine
                # switch during recognition must not forward the previous frame.
                self.session.cached = None
                self.session.original = ""
                self.session.refined = False
                self.session.source_moved = False
                self.surface.reset_scroll_notice()
            if (
                not unchanged
                and self.session.live
                and self.session.compact
                and not self.card.visible()
            ):
                self.surface.hide_layer()
                self.session.layers = None
                self.session.answer = ""
                self.session.providers = ()
                self.surface.refresh_scroll()
                self.actions.paint("读字中…")
            self.session.last = thumbnail
            self.session.busy = True
            self.session.started = time.perf_counter()
            self.workers.submit(
                token, image, None, self.session.direction, self.session.engine, live=self.session.live
            )
        except Exception:
            self.session.busy = False
            self.retry_at = 0.0
            self.actions.paint("截图失败")
            self.session.last = None
            if self.session.live:
                self.root.after(2000, self.scan, token)

    def pending_note(self) -> str:
        if (
            self.session.answer
            or not self.session.original
            or not self.session.cached
            or self.session.engine == tr.OCR_ONLY
        ):
            return ""
        if self.retry_at:
            return status_label(self.session.hint) + (
                ui("  ·  稍后自动重试")
                if self.session.live and not self.session.paused
                else ui("  ·  可切换引擎")
            )
        if self.session.busy and self.session.hint == "正在本机精译…":
            return ui("正在本机精译…")
        if self.session.busy and self.session.hint == "翻译中…":
            return ui("正在翻译…")
        return ""

    def ensure_result_poll(self) -> None:
        """Arm a single Tk timer on selection entry. Idle sessions have no producer."""
        if self._result_timer is None and (
            self.session.region or self.session.phase in ("pick", "run")
        ):
            self._result_timer = self.root.after(RESULT_MS, self.poll)

    def poll(self) -> None:
        """Apply worker results on the Tk thread for the active capture only."""
        self._result_timer = None
        if self.session.phase == "idle" and not self.session.region:
            return
        self.ensure_result_poll()
        while not self.workers.results.empty():
            result = self.workers.results.get_nowait()
            if not self.session.accepts(result.task_id) or not self.actions.current_translation():
                continue
            task_id, layers, text, note = result.task_id, result.layers, result.text, result.note
            if text is None:
                if self.session.original != result.original:
                    self.retry_at = 0.0
                self.session.original, self.session.cached = result.original, result.cached
                if not self.session.answer:
                    self.card.set_engine(self.session.engine)
                # Retain OCR metadata, but don't flash a preview in front of a result
                # already waiting in the queue or a retry of the same failed request.
                if (
                    self.session.engine == tr.OCR_ONLY
                    or self.retry_at
                    or not self.workers.results.empty()
                ):
                    continue
                self.session.hint = note
                if not self.session.answer and self.session.view_mode == view_modes.CARD:
                    self.session.elapsed = time.perf_counter() - self.session.started
                    self.card.draw_card(self.session.original, ui("原文  ·  正在翻译"))
                    self.actions.paint()
                elif not self.session.answer and self.session.view_mode == view_modes.DUAL:
                    self.actions.display()
                else:
                    self.actions.paint()
                continue
            replaces_quick = result.refined and bool(self.session.answer)
            if replaces_quick and (layers is None or not text):
                self.session.busy = False
                self.actions.refine_feedback(note or "精译失败，已保留快译")
                self.actions.paint()
                continue
            previous_answer = self.session.answer
            was_refining = self.session.refining
            if was_refining:
                self.session.refining = False
                self.session.busy = False
                if layers is None or not text:
                    self.actions.refine_feedback(note or "无法完成本机精译，已保留当前结果")
                    self.actions.paint()
                    if self.session.live and not self.session.paused:
                        self.root.after(430, self.scan, task_id)
                    continue
                self.session.refined = True
                self.session.show = True
                self.session.peeking = False
            repeated = (
                self.retry_at
                and result.retry_after
                and self.session.hint == note
                and (
                    (self.surface.visible() and not self.surface.progress)
                    or self.card.visible()
                )
            )
            self.session.hint = note
            self.retry_at = time.monotonic() + result.retry_after if result.retry_after else 0.0
            self.session.busy = False
            self.session.answer = text
            self.session.providers = result.providers if layers is not None and text else ()
            self.session.elapsed = time.perf_counter() - self.session.started
            if layers is not None:
                self.session.layers = layers
                if result.providers and (was_refining or self.session.engine in (tr.AUTO, tr.CUSTOM)):
                    self.card.set_engine(*result.providers)
                if replaces_quick and self.session.history[:1] == [(self.session.original, previous_answer)]:
                    self.session.history.pop(0)
                self.session.remember()
                self.actions.display()
                if was_refining:
                    self.actions.refine_feedback("本机精译完成")
                if not replaces_quick:
                    self.toolbar.bird(True)
                    self.root.after(145, self.toolbar.bird)
                    self.actions.lift_menu()
            elif not repeated:
                self.session.layers = None
                if self.pending_note():
                    self.actions.display()
                else:
                    self.actions.show_failure(note)
                if note.startswith("没看清"):
                    self.session.cached = None
            if not replaces_quick:
                self.actions.on_result(text, note)
            if self.session.live:
                delay = 1500 if self.retry_at else 430 if self.session.last else 4000
                self.root.after(delay, self.scan, task_id)
            if result.provisional:
                # Give Tk a paint cycle even when both results reach the queue together.
                return
