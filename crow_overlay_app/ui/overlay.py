"""Coordinate one translation desktop on the Tk thread."""

import queue
import sys
import time
import tkinter as tk
from dataclasses import dataclass

from PIL import ImageChops

from crow_overlay_app.config.language import status_label, ui
from crow_overlay_app.paths import CODE_ENTRY
from crow_overlay_app.platform import shortcut as crow_shortcut
from crow_overlay_app.platform import sound, wheel, win32
from crow_overlay_app.platform.hotkeys import (
    CODE,
    ESCAPE,
    LIVE,
    SINGLE,
    HotkeyCoordinator,
    StartupSignal,
)
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate import saved
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.translate.workers import WorkerPool
from crow_overlay_app.ui import projection as pr
from crow_overlay_app.ui.actions import OverlayActions
from crow_overlay_app.ui.appearance import watch_theme
from crow_overlay_app.ui.card import ResultCard
from crow_overlay_app.ui.menu import Menu
from crow_overlay_app.ui.selection import SelectionController
from crow_overlay_app.ui.theme import px, theme_name, tokens
from crow_overlay_app.ui.toolbar import ToolbarController
from crow_overlay_app.ui.updater import Updates
from crow_overlay_app.ui.windows import OverlayWindows

IDLE_KEY_MS = 32
ACTIVE_KEY_MS = 10
RESULT_MS = 25


@dataclass(frozen=True, slots=True)
class OverlayPolicy:
    persist: bool = True
    focus: bool = True
    dismiss_on_click: bool = True
    wheel: bool = True


class OverlayController(
    SelectionController, OverlayWindows, ToolbarController, ResultCard, OverlayActions
):
    def __init__(
        self,
        root: tk.Tk,
        *,
        captures,
        session: TranslationSession,
        workers: WorkerPool,
        policy: OverlayPolicy = OverlayPolicy(),
    ) -> None:
        self.root = root
        self.session = session
        self.policy = policy
        self.workers = workers
        self.captures = captures
        self.hotkeys: HotkeyCoordinator | None = None
        self.keys = queue.Queue()
        self._escape_active = False
        self._result_timer: str | None = None
        self._retry_at = 0.0
        self._interaction_timer: str | None = None
        self._wink_timer: str | None = None
        self.dragging = None
        self.expanded = False
        self.hover = ""
        self.speech = None
        self.mouse_was_down = False
        self.notice = ""
        self.tip_job = None
        self.desktop_left, self.desktop_top, self.desktop_width, self.desktop_height = (
            win32.virtual_screen()
        )
        self.capture_choice = tk.BooleanVar(self.root, value=pr.capture_enabled())
        self.dark = None
        self.hint = ""
        self.popup = None
        self.translator_settings = None
        self.appearance = None
        self.tokens = tokens(theme_name())
        self.theme_watch = None
        self.menu = Menu(self.root)
        self.updates = Updates(
            root, root.quit, busy=lambda: self.session.phase != "idle" or self.menu.visible()
        )
        self.build_windows()
        self.build_card()
        self.bar.bind("<Map>", self.toolbar_mapped, add="+")
        self.canvas.bind("<Motion>", self.over_toolbar)
        self.canvas.bind("<Leave>", self.over_toolbar)
        self.selection_canvas.bind("<ButtonPress-1>", self.down)
        self.selection_canvas.bind("<B1-Motion>", self.drag)
        self.selection_canvas.bind("<ButtonRelease-1>", self.up)
        for w in (self.selector, self.bar, self.overlay, self.card, self.rim):
            w.bind("<Button-3>", lambda e: self.stop())
        self.canvas.configure(cursor="hand2")
        self.code_ready = CODE_ENTRY.is_file() or getattr(sys, "frozen", False)
        self.canvas.bind("<Button-3>", self.open_options)

    def invalidate(self) -> None:
        """Cancel both queued work and results that have already reached Tk."""
        self._retry_at = 0.0
        self.session.advance()
        self.workers.cancel()

    def stop(self, idle: bool = False, keep_capture: bool = False) -> None:
        """A settings dialog may retranslate only the selection that opened it."""
        if self.translator_settings is not None:
            self.translator_settings.close()
        super().stop(idle, keep_capture)

    def on_result(self, text: str, note: str) -> None:
        """One quiet cue per successful command, or the first result of a live selection."""
        if not text or note or (self.session.live and self.session.first_result_seen):
            return
        self.session.first_result_seen = True
        sound.notify_ready()

    def check_event(self, signal: StartupSignal) -> None:
        if signal.requested() and self.session.phase == "idle":
            self.home()
        self.root.after(500, self.check_event, signal)

    def hide_home(self) -> None:
        if self.session.phase == "idle":
            if self.menu.visible():
                self.root.after(900, self.hide_home)
            else:
                self.bar.withdraw()

    def refresh_appearance(self, name: str) -> None:
        if self.appearance == name:
            return
        if self.dragging or self.session.phase == "pick":
            self.root.after(200, lambda: self.refresh_appearance(theme_name()))
            return
        self.apply_theme(name)

    @property
    def card_gap(self) -> int:
        return px(self.tokens.size.card_gap, self.tool_scale)

    def run(self, signal: StartupSignal | None = None, *, quiet: bool = False) -> int:
        """Own all Tk callbacks and release desktop resources even on startup failure."""
        host = None
        try:
            self.apply_theme(self.tokens.name)
            self.theme_watch = watch_theme(self.root, self.refresh_appearance, self.appearance)
            if signal is not None:
                self.hotkeys = HotkeyCoordinator(self.captures, self.keys)
                if not self.hotkeys.start():
                    if quiet:
                        return 2
                    from tkinter import messagebox

                    messagebox.showerror(
                        ui("墨翎"), ui("快捷键被占用，请检查 Alt + X 和 Alt + Shift + X。")
                    )
                    return 2
                self.check_event(signal)
                if not quiet:
                    self.home()
                    self.root.after(6500, self.hide_home)
                self.updates.start()
                from crow_overlay_app.ui import companion

                host = companion.attach(self.root, self.theme_watch)
            self.workers.start()
            self.poll_keys()
            self.root.mainloop()
            return 0
        finally:
            if host:
                host.close()
            self.updates.close()
            if self.theme_watch:
                self.theme_watch.close()
            self.scroll_lock.close()
            self.quiet()
            if self.hotkeys:
                self.hotkeys.close()
            if self.translator_settings is not None:
                self.translator_settings.close()
            self.workers.close()
            self.captures.release()
            # The app owns the Tcl interpreter. Drop delayed UI work before teardown.
            for timer in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.tk.call("after", "cancel", timer)
            self.root.destroy()

    def scan(self, token: int) -> None:
        """Capture the current selection unless a newer request has replaced it."""
        if (
            token != self.session.epoch
            or not self.session.region
            or self.session.paused
            or self.session.busy
        ):
            return
        if not self.current_translation():
            self.stop()
            return
        if self.adjusting:
            self.root.after(150, self.scan, token)
            return
        try:
            image = self.grab_source(self.session.region)
            thumbnail = image.convert("L")
            thumbnail.thumbnail((640, 400))
            unchanged = (
                self.session.last is not None
                and ImageChops.difference(thumbnail, self.session.last).getextrema()[1] < 22
            )
            if unchanged:
                # Retry the same frame quietly. Changed content can still hit a local
                # translation or an unblocked provider during a service cooldown.
                if not self._retry_at or time.monotonic() < self._retry_at:
                    if self.session.live:
                        self.root.after(1500 if self._retry_at else 650, self.scan, token)
                    return
            else:
                self._retry_at = 0.0
                # The worker has not supplied OCR for this frame yet. An engine
                # switch during recognition must not forward the previous frame.
                self.session.cached = None
                self.session.original = ""
            if (
                not unchanged
                and self.session.live
                and self.session.compact
                and not self.card.winfo_ismapped()
            ):
                self.hide_layer()
                self.session.layers = None
                self.session.answer = ""
                self.paint("读字中…")
            self.session.last = thumbnail
            self.session.busy = True
            self.session.started = time.perf_counter()
            self.workers.submit(token, image, None, self.session.direction, self.session.engine)
        except Exception:
            self.session.busy = False
            self._retry_at = 0.0
            self.paint("截图失败")
            self.session.last = None
            if self.session.live:
                self.root.after(2000, self.scan, token)

    def display(self) -> None:
        """Prefer the requested projection and preserve full text when space is limited."""
        status = self.pending_note()
        was_visible = self.overlay.winfo_ismapped() or self.session.peeking
        self.session.compact = self.session.engine != tr.OCR_ONLY
        if (
            self.session.compact
            and self.session.view_mode != pr.CARD
            and (self.session.layers or status)
        ):
            self.card.withdraw()
            if not self.session.show:
                self.hide_layer()
                self.paint()
                return
            if self.draw_layer(status):
                self.paint()
                if (
                    not was_visible
                    and not self.session.live
                    and self.policy.focus
                    and not self.menu.visible()
                ):
                    self.bar.focus_force()
                return
        self.hide_layer()
        if status:
            self.draw_card(self.session.original, status)
        else:
            self.draw_card(
                self.session.answer if self.session.show else self.session.original,
                ui("译文") if self.session.show else ui("原文"),
            )
        self.paint()
        if self.session.view_mode != pr.CARD and self.session.engine != tr.OCR_ONLY and not status:
            self.show_tip(ui("空间不足，已显示全文"))

    def pending_note(self) -> str:
        if (
            self.session.answer
            or not self.session.original
            or not self.session.cached
            or self.session.engine == tr.OCR_ONLY
        ):
            return ""
        if self._retry_at:
            return status_label(self.hint) + (
                ui("  ·  稍后自动重试")
                if self.session.live and not self.session.paused
                else ui("  ·  可切换引擎")
            )
        if self.session.busy and self.hint == "翻译中…":
            return ui("正在翻译…")
        return ""

    def poll_keys(self) -> None:
        """Discard out-of-order keyboard events before changing capture ownership."""
        try:
            self._dispatch_keys()
        finally:
            active = self.session.phase != "idle" or self.session.capture_ticket is not None
            if self.hotkeys and active != self._escape_active:
                self.hotkeys.set_active(active)
                self._escape_active = active
            self.root.after(ACTIVE_KEY_MS if active else IDLE_KEY_MS, self.poll_keys)

    def _dispatch_keys(self) -> None:
        if self.session.capture_ticket and not self.current_translation():
            self.stop()
        while not self.keys.empty():
            item = self.keys.get()
            if isinstance(item, wheel.InlineClick):
                if item is self.scroll_lock.gesture:
                    self.finish_inline()
                continue
            key, ticket = item if isinstance(item, tuple) else (item, None)
            if ticket is not None and ticket != self.captures.current():
                continue
            if key == ESCAPE:
                if self.translator_settings is not None:
                    self.translator_settings.close()
                elif self.menu.visible():
                    self.menu.back()
                elif (
                    self.session.phase in ("waiting", "pick")
                    or not crow_shortcut.cancel_code_picker()
                ):
                    self.stop()
            elif key in (SINGLE, LIVE):
                self.begin(key == LIVE, ticket)
            elif key == CODE:
                self.open_code(True, ticket)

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
            if not self.session.accepts(result.task_id) or not self.current_translation():
                continue
            task_id, layers, text, note = result.task_id, result.layers, result.text, result.note
            if text is None:
                if self.session.original != result.original:
                    self._retry_at = 0.0
                self.session.original, self.session.cached = result.original, result.cached
                self.buttons[3].configure(text=ui("引擎 · ") + ui(self.session.engine))
                # Retain OCR metadata, but don't flash a preview in front of a result
                # already waiting in the queue or a retry of the same failed request.
                if self._retry_at or not self.workers.results.empty():
                    continue
                self.hint = note
                if not self.session.answer and (
                    self.session.view_mode == pr.CARD or self.session.engine == tr.OCR_ONLY
                ):
                    self.session.elapsed = time.perf_counter() - self.session.started
                    self.draw_card(
                        self.session.original,
                        ui("离线识别")
                        if self.session.engine == tr.OCR_ONLY
                        else ui("原文  ·  正在翻译"),
                    )
                    self.paint()
                elif not self.session.answer and self.session.view_mode == pr.DUAL:
                    self.display()
                else:
                    self.paint()
                continue
            repeated = (
                self._retry_at
                and result.retry_after
                and self.hint == note
                and (
                    (self.overlay.winfo_ismapped() and not getattr(self.pane, "progress", False))
                    or self.card.winfo_ismapped()
                )
            )
            self.hint = note
            self._retry_at = time.monotonic() + result.retry_after if result.retry_after else 0.0
            self.session.busy = False
            self.session.answer = text
            self.session.elapsed = time.perf_counter() - self.session.started
            if layers is not None:
                self.session.layers = layers
                if result.providers and self.session.engine in (tr.AUTO, tr.CUSTOM):
                    self.buttons[3].configure(text=ui("引擎 · ") + ui(result.providers[-1]))
                self.session.remember()
                self.display()
                self.bird(True)
                self.root.after(145, self.bird)
                if self.menu.visible():
                    self.menu.win.lift()
            elif not repeated:
                self.session.layers = None
                self.session.compact = False
                if self.pending_note():
                    self.display()
                else:
                    self.hide_all()
                    self.position(
                        *self.dock(
                            self.session.region,
                            *self.tool_layout(compact=False).size,
                            self.workarea(self.session.region),
                        )
                    )
                    self.paint(note)
                if note.startswith("没看清"):
                    self.session.cached = None
            self.on_result(text, note)
            if self.session.live:
                delay = 1500 if self._retry_at else 430 if self.session.last else 4000
                self.root.after(delay, self.scan, task_id)


def main() -> int:
    """Launch one desktop translator per Windows session."""
    win32.enable_dpi_awareness()
    quiet = "--startup" in sys.argv
    signal = StartupSignal(notify_existing=not quiet)
    try:
        if not signal.owner:
            return 0
        root = tk.Tk()
        root.withdraw()
        workers = WorkerPool(pr.render)
        workers.service = saved.load()
        app = OverlayController(
            root,
            captures=crow_shortcut.captures,
            session=TranslationSession(tr.load_engine(), pr.preferred()),
            workers=workers,
        )
        return app.run(signal, quiet=quiet)
    finally:
        signal.close()
