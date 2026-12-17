"""Coordinate reader tasks, capture ownership and transparent results on the UI thread."""

from __future__ import annotations

import hashlib
import queue
import threading
import time
from tkinter import TclError
from typing import TYPE_CHECKING, Callable
from urllib.parse import urlsplit

from crow_overlay_app.code_reader import profiles
from crow_overlay_app.code_reader.annotations import Explanation, comment_format
from crow_overlay_app.code_reader.engine import explain
from crow_overlay_app.code_reader.quick import preview as quick_preview
from crow_overlay_app.config.language import model_title, ui
from crow_overlay_app.config.providers import CUSTOM, KEY_PROVIDERS, PRESETS, levels
from crow_overlay_app.platform import shortcut, sound, win32

if TYPE_CHECKING:
    from PIL import Image

    from crow_overlay_app.ui.reader.editor import CodeEditorPane
    from crow_overlay_app.ui.reader.window import CodeReaderWindow


type Area = tuple[int, int, int, int]
type CaptureInfo = tuple[Area, Image.Image, dict[int, Area], int]
type FrameId = tuple[tuple[int, int], bytes]
type OcrResult = tuple[str, CaptureInfo, bool, FrameId]

MAX_CACHED_RESULTS = 12
ACTIVE_POLL_MS = 15
IDLE_POLL_MS = 80


class CodeReaderController:
    """Use the cancellation event as the identity of each worker request.

    Native shortcut listeners and workers only publish queue entries. All UI
    calls and capture ownership changes run on the Tk thread.
    """

    def __init__(
        self, window: CodeReaderWindow, event: int | None = None, capture_event: int | None = None
    ) -> None:
        self.window = window
        self.root = window.root
        self.inline, self.hud = window.inline, window.hud
        self.event, self.capture_event = event, capture_event
        self.events = queue.Queue()
        self.hotkey = shortcut.Shortcut(lambda ticket: self.events.put(("capture", ticket)))
        self.job = self.selection = None
        self.mode = self.capture_timer = None
        self.capture_ticket = self.last_request = None
        self.capture_info = self.frame_id = None
        self.quick_result = self.first_result = None
        self.hud_area = self.hud_result = None
        self.hud_pending = self.hud_enabled = False
        self.notes_cache: dict[bytes, Explanation] = {}

    @property
    def editor(self) -> CodeEditorPane:
        return self.window.editor

    def start(self) -> None:
        """Start hotkey delivery after the window and editor have been assembled."""
        self.hotkey.start()
        self.window.sync_key()
        self.root.after(10, self.poll)

    def close(self) -> None:
        """Cancel work before the owning Tk interpreter is destroyed."""
        if self.job:
            self.job.set()
            self.job = None
        self.hotkey.close()
        if self.selection:
            self.selection.close()
            self.selection = None
        self.clear_hud()
        shortcut.captures.release()
        self.notes_cache.clear()

    @staticmethod
    def load_profile() -> tuple[profiles.Service | None, str, str]:
        """Restore the service, model and reasoning preference together."""
        service = profiles.load_profile()
        model, effort = profiles.speed(profiles.identify(service), service)
        return service, model, effort

    def sync_hud(self) -> None:
        """Refresh consent for this exact endpoint and model."""
        self.hud_enabled = profiles.hud_enabled(self.window.service, self.window.model_name)
        self.window.set_hud_switch(self.hud_enabled)

    def provider(self) -> str:
        name = profiles.identify(self.window.service)
        if name == CUSTOM:
            return urlsplit(self.window.service[0]).hostname
        return name

    def available_models(self) -> tuple[str, ...]:
        """Offer presets only for the current endpoint, never sharing its credential."""
        name = profiles.identify(self.window.service)
        return tuple(dict.fromkeys((*PRESETS[name].models, self.window.model_name)))

    def select_model(self, model: str) -> None:
        """Switch this session only. A different model needs its own HUD opt-in."""
        window = self.window
        if self.job or window.settings or self.selection or self.capture_timer or self.hud_pending:
            return
        if model not in self.available_models() or model == window.model_name:
            return
        endpoint = ""
        if window.service:
            endpoint, _, key = window.service
            window.service = (endpoint, model, key)
        choices = levels(endpoint, model)
        if window.effort not in choices:
            window.effort = choices[0]
        window.model_name = model
        self.notes_cache.clear()
        window.sync_hud()
        window.view(window.viewing)
        window.set_status(ui("本次使用 {0}。", model_title(model)))

    def toggle_hud(self) -> None:
        """Require consent before sending recognized text automatically."""
        if self.job:
            return
        if not self.hud_enabled:
            if not self.window.confirm_hud(
                ui("启用原位提示"),
                ui(
                    "按 Alt + C 框选并松手，识别出的代码文字将直接发送给 {0} （{1}）。\n\n截图仅在本机处理。请避开密钥和敏感内容。\n需要先校对时，可点窗口里的「框选代码」。",
                    ui(self.provider()),
                    model_title(self.window.model_name),
                ),
            ):
                return
        try:
            profiles.set_hud(self.window.service, self.window.model_name, not self.hud_enabled)
        except OSError:
            self.window.set_status(ui("无法保存原位提示偏好。"))
            return
        self.sync_hud()
        self.window.set_status(
            ui("Alt + C 松手后自动解读。") if self.hud_enabled else ui("已改为先校对再生成。")
        )

    def generate(self) -> str:
        """Toggle editing, cancellation or a model request on the current source."""
        if self.window.settings:
            self.window.show()
        elif self.job:
            self.job.set()
            self.window.set_status(ui("正在取消…"))
        elif self.editor.viewing:
            self.editor.view(False)
        elif self.provider() in KEY_PROVIDERS and not self.window.service[2]:
            self.window.configure_service()
        elif self.editor.text().strip():
            code = self.editor.text()
            service, effort, model = self.window.service, self.window.effort, self.window.model_name
            fast = service is None and profiles.fast_enabled(model)
            self.cache_key = hashlib.sha256(repr((code, service, effort, model)).encode()).digest()
            if self.cache_key in self.notes_cache:
                self._finish_model(self.notes_cache[self.cache_key])
                self.window.set_status(ui("已复用本次运行的注释，未请求模型。"))
                return "break"

            def request(cancel: threading.Event) -> Explanation:
                def preview(result: Explanation) -> None:
                    if not cancel.is_set():
                        self.events.put(("preview", (cancel, result)))

                return explain(code, cancel, service, effort, model, preview, fast=fast)

            self.run("model", request)
            # The network request is already running. Only display local
            # syntax hints if we can identify an operation in this snippet.
            self.quick_result = quick_preview(code)
            if self.quick_result:
                if self.hud_pending:
                    self.update_hud(self.quick_result)
                self.editor.finish(self.quick_result)
                self.window.busy(True)
                self.progress_text = None
                self.show_progress()
        else:
            self.window.set_status(ui("请先粘贴、输入或框选一段代码。"))
        return "break"

    def _finish_model(self, result: Explanation) -> None:
        """Publish a completed answer once, whether fresh or cached."""
        self.editor.finish(result)
        self.update_hud(result, final=True)
        if result.get("comments") and not result.get("local"):
            sound.notify_ready()

    def run(self, mode: str, work: Callable[[threading.Event], Explanation | OcrResult]) -> None:
        """Run one cancellable task and post its outcome to the UI queue."""
        cancel = self.job = threading.Event()
        self.started = time.monotonic()
        self.first_result = None
        self.progress_text = None
        self.previous = (self.editor.result, self.editor.demo)
        self.quick_result = None
        self.mode = mode

        def worker() -> None:
            try:
                data = work(cancel)
            except (RuntimeError, ValueError, InterruptedError, TimeoutError) as exc:
                data = str(exc)
                kind = "error"
            except Exception:
                data = (
                    ui("解读失败，请稍后重试。")
                    if mode == "model"
                    else ui("截图识别失败，请粘贴代码。")
                )
                kind = "error"
            else:
                kind = mode
            self.events.put(("result", (cancel, kind, data)))

        # Allow the CLI watchdog to release the subprocess on window close.
        threading.Thread(target=worker, daemon=False).start()
        self.window.busy(True)
        self.show_progress()

    def show_progress(self) -> None:
        if self.job.is_set():
            return
        elapsed_seconds = int(time.monotonic() - self.started)
        message = (
            model_title(self.window.model_name) + ui(" 解读中")
            if self.mode == "model"
            else ui("本地识别中")
        )
        if self.quick_result:
            message = ui("本地提示  ·  等待模型解读")
        if self.first_result is not None:
            message = ui("首条结果 {0:.1f} 秒  ·  继续生成", self.first_result)
        current = f"{message}…  {elapsed_seconds} s"
        if current != self.progress_text:
            self.window.set_status(current)
            self.progress_text = current
            if self.hud_pending and not self.hud_result:
                self.hud_message(
                    (ui("正在解读") if self.mode == "model" else ui("正在识别"))
                    + ui("  ·  {0} 秒", elapsed_seconds)
                )

    def preview(self, cancel: threading.Event, result: Explanation) -> None:
        """Present a partial answer only if its request is still active."""
        if self.job is not cancel or cancel.is_set():
            return
        if self.first_result is None:
            self.first_result = time.monotonic() - self.started
        if self.hud_pending:
            if result["comments"]:
                self.update_hud(result)
            return
        if result["comments"]:
            scroll = self.editor.output.yview()[0] if self.editor.viewing else 0
            self.editor.finish(result)
            self.editor.output.yview_moveto(scroll)
            self.window.busy(True)
        else:
            self.window.summary.configure(text=result["summary"])
        self.progress_text = None
        self.show_progress()

    def receive(
        self, cancel: threading.Event, kind: str, data: Explanation | OcrResult | str
    ) -> None:
        """Apply one task completion and discard results from superseded workers."""
        if self.job is not cancel:
            return
        self.job = None
        if (self.first_result is not None or self.quick_result) and (
            cancel.is_set() or kind == "error"
        ):
            self.editor.result, self.editor.demo = self.previous
            if self.editor.result:
                self.editor.finish(self.editor.result, self.editor.demo)
            self.editor.view(False)
        self.window.busy(False)
        if cancel.is_set():
            self.window.set_status(ui("已取消，原码已保留。"))
        elif kind == "error":
            if self.quick_result:
                local = dict(self.quick_result, summary=ui("仅本地提示 · ") + data)
                self.editor.finish(local)
                self.update_hud(local, final=True)
            elif self.hud_pending:
                self.window.show()
            self.window.set_status(data)
        elif kind == "model":
            if len(self.notes_cache) >= MAX_CACHED_RESULTS:
                self.notes_cache.pop(next(iter(self.notes_cache)))
            self.notes_cache[self.cache_key] = data
            self._finish_model(data)
            elapsed = time.monotonic() - self.started
            first = (
                ui("首条 {0:.1f} 秒  ·  ", self.first_result)
                if self.first_result is not None
                else ""
            )
            self.window.set_status(
                ui(
                    "{0}完成 {1:.1f} 秒  ·  {2}",
                    first,
                    elapsed,
                    model_title(self.window.model_name),
                )
            )
        elif data[0].strip():
            self.editor.replace(data[0], data[1])
            self.frame_id = data[3]
            self.window.set_status(ui("本地识别完成，请校对数字、标点和缩进。"))
            if self.hud_pending:
                self.begin_hud()
            elif data[2]:
                # Opening the HUD during OCR changes the output view,
                # not the automatic request already started by the hotkey.
                self.generate()
        else:
            if self.hud_pending:
                self.window.show()
            self.window.set_status(ui("没有识别到代码，请放大字号后重试，或直接粘贴。"))

    def clear_hud(self) -> None:
        self.hud_pending = False
        self.hud_area = self.hud_result = None
        self.inline.hide()
        self.hud.hide()

    def dismiss_hud(self) -> None:
        # Only an explicit close cancels the request. Losing the original
        # screen coordinates must not silently throw away a result.
        if self.hud_pending and self.job:
            self.job.set()
        self.clear_hud()

    def hud_message(self, title: str, detail: str = "", *, transient: bool = False) -> None:
        if self.hud_area:
            try:
                self.hud.display(self.hud_area, title, detail, transient=transient)
            except (OSError, TclError):
                self.window.show()

    def detach_hud(self) -> None:
        if self.hud_result:
            self.hud_card(self.hud_result)
        elif self.hud_pending:
            self.hud_message(ui("正在解读…"))

    def hud_card(self, result: Explanation) -> None:
        notes = result["comments"]
        rows = [result["summary"]]
        for number, note in sorted(notes.items())[:3]:
            rows.append(ui("第 {0} 行   {1}", number, note[:55]) + ("…" if len(note) > 55 else ""))
        if len(notes) > 3:
            rows.append(ui("展开查看全部 {0} 条注释", len(notes)))
        self.hud_message(ui("本地提示") if result.get("local") else ui("选段解读"), "\n".join(rows))

    def begin_hud(self) -> None:
        """Check local recognition and credentials before automatic generation."""
        area, snapshot, boxes, line_count = self.capture_info
        if (
            not boxes
            or len(self.editor.text()) > 12000
            or line_count > 300
            or self.provider() in KEY_PROVIDERS
            and not self.window.service[2]
        ):
            self.window.show()
            self.window.set_status(ui("请检查选段长度、识别结果或模型密钥。"))
            return
        try:
            shortest_line = min(boxes, key=lambda line: boxes[line][2])
            self.inline.show(
                area, snapshot, boxes, {shortest_line: ui("解读中…")}, "· ", 0.7, pending=True
            )
        except (OSError, RuntimeError, TclError):
            # Captured text is still valid. Show the answer in the HUD
            # when the editor moved or the transparent layer is unavailable.
            self.inline.hide()
        self.generate()

    def update_hud(self, result: Explanation, final: bool = False) -> None:
        """Refresh line-end hints, falling back to the HUD card if needed."""
        if not self.hud_pending:
            return
        prefix, end = comment_format(result["language"])
        if end:
            prefix = "▸ "
        try:
            count = self.inline.refresh(
                self.capture_info[2], result["comments"], prefix, self.window.alpha.get() / 100
            )
        except (OSError, RuntimeError, TclError):
            self.inline.hide()
            count = 0
        self.hud_result = result
        if final:
            self.hud_pending = False
        if count and result.get("local"):
            self.hud_message(ui("本地提示 · AI 未完成") if final else ui("本地提示 · AI 解读中"))
        elif count:
            self.hud_message(
                ui("{0} 条行尾注释", count) if final else ui("已显示 {0} 条…", count),
                transient=final,
            )
        else:
            if final:
                self.inline.hide()
            self.hud_card(result)

    def yield_capture(self) -> None:
        """Remove each stage of the screen operation before releasing the desktop."""
        if self.selection:
            self.end_selection(background=True)
        if self.capture_timer is not None:
            self.root.after_cancel(self.capture_timer)
            self.capture_timer = None
            if self.root.state() == "withdrawn":
                self.root.iconify()
        if self.job and (self.mode == "ocr" or self.hud_pending):
            self.job.set()
            self.job = None  # queued previews and completions no longer match
            self.window.busy(False)
            self.window.set_status(ui("已切换框选，原码已保留。"))
        self.clear_hud()
        self.capture_ticket = None
        shortcut.captures.release()

    def check_capture(self) -> None:
        if self.capture_ticket is None:
            return
        current = shortcut.captures.current()
        if current != self.capture_ticket and not (current & 1):
            self.yield_capture()
        elif not (
            self.selection
            or self.capture_timer
            or self.hud_pending
            or self.inline.window
            or self.hud.win
            or (self.job and self.mode == "ocr")
        ):
            self.capture_ticket = None
            shortcut.captures.release()

    def request_capture(self, ticket: int | None) -> None:
        """Handle each reader ticket once, including the second-press cancellation."""
        if (
            not (ticket and ticket & 1)
            or ticket != shortcut.captures.current()
            or ticket == self.last_request
        ):
            return
        self.last_request = ticket
        if self.capture_ticket and ticket - self.capture_ticket > 2:
            # C -> X -> C can finish before the reader's next poll.
            self.yield_capture()
        if self.selection:
            self.end_selection()
            return
        if self.capture_timer is not None:
            self.root.after_cancel(self.capture_timer)
            self.capture_timer = None
            if self.hud_pending:
                self.dismiss_hud()
                self.root.iconify()
            else:
                self.window.show()
            return
        if self.hud_pending or self.inline.window or self.hud.win:
            self.dismiss_hud()
            return
        if self.window.settings:
            self.window.show()
        elif self.job:
            self.window.show()
            self.window.set_status(ui("请先取消或等待当前任务完成。"))
        else:
            self.capture(auto=self.hud_enabled, ticket=ticket)

    def capture(self, auto: bool = False, ticket: int | None = None) -> None:
        """Acquire the shared selection slot before hiding the reader."""
        self.window.theme_menu.close()
        if self.window.settings:
            self.window.show()
            return
        if self.job or self.selection:
            return
        switch = shortcut.captures
        ticket = switch.request(True) if ticket is None else ticket
        if ticket != switch.current():
            return
        if not switch.acquire(ticket):
            self.root.after(10, self.capture, auto, ticket)
            return
        self.capture_ticket = ticket
        # Load language data while the user draws. This reads no screen pixels.
        from crow_overlay_app.ocr.code import prewarm

        threading.Thread(target=prewarm, daemon=True).start()
        self.root.withdraw()
        self.clear_hud()
        self.hud_pending = auto
        self.selection = self.window.open_selection(ticket, auto)

    def end_selection(self, area: Area | None = None, background: bool = False) -> str | None:
        """Close the picker before capturing the pixels beneath it."""
        if not self.selection:
            return
        selection, self.selection = self.selection, None
        selection.close()
        if area:
            self.capture_timer = self.root.after(16, self.read_region, area)
        elif background or self.hud_pending:
            self.hud_pending = False
            self.root.iconify()
        else:
            self.window.show()
        return "break"

    def read_region(self, area: Area) -> None:
        """Reuse unchanged crops or send the selected image to the local OCR worker."""
        self.capture_timer = None
        if self.capture_ticket != shortcut.captures.current():
            self.yield_capture()
            return
        try:
            from crow_overlay_app.ocr.code import recognize_layout

            image = self.window.grab_region(area)
        except Exception:
            self.window.show()
            self.window.set_status(ui("请检查截图权限和 Pillow，或改用粘贴。"))
            return
        auto = self.hud_pending
        if auto:
            self.root.iconify()
            self.hud_area = area
        else:
            self.window.show()
        # Reuse only a pixel-identical last selection with unedited text.
        # A different origin is fine because line boxes are crop-relative.
        frame_id = (image.size, hashlib.sha256(image.tobytes()).digest())
        if self.capture_info and self.frame_id == frame_id:
            _, snapshot, boxes, count = self.capture_info
            self.capture_info = area, snapshot, boxes, count
            if auto:
                self.editor.view(False)
                self.begin_hud()
            else:
                self.editor.view(False)
                self.window.set_status(ui("选区相同，已复用本地识别结果，请校对。"))
            return

        def read(_: threading.Event) -> OcrResult:
            code, boxes = recognize_layout(image)
            return code, (area, image.convert("L"), boxes, len(code.split("\n"))), auto, frame_id

        self.run("ocr", read)

    def project_notes(self) -> None:
        if self.window.settings:
            self.window.show()
            return
        if not self.editor.viewing or not self.capture_info or self.job:
            return
        self.root.iconify()
        self.capture_ticket = shortcut.captures.request(True)
        self.capture_timer = self.root.after(280, self.place_notes)

    def place_notes(self) -> None:
        self.capture_timer = None
        if self.capture_ticket != shortcut.captures.current():
            self.yield_capture()
            return
        if self.root.state() != "iconic" or not self.capture_info or not self.editor.result:
            return
        if not shortcut.captures.acquire(self.capture_ticket):
            self.capture_timer = self.root.after(10, self.place_notes)
            return
        area, snapshot, boxes, _ = self.capture_info
        prefix = comment_format(self.editor.result["language"])[0]
        if prefix in ("/* ", "<!-- "):
            prefix = "▸ "
        try:
            count = self.inline.show(
                area,
                snapshot,
                boxes,
                self.editor.result["comments"],
                prefix,
                self.window.alpha.get() / 100,
            )
            self.hud_area = area
            self.hud_result = self.editor.result
            self.hud_message(ui("{0} 条行尾注释", count))
        except (RuntimeError, OSError, TclError) as exc:
            self.inline.hide()
            self.window.show()
            self.window.set_status(
                str(exc) if isinstance(exc, RuntimeError) else ui("无法贴回，请检查选区后重试。")
            )

    @property
    def active(self) -> bool:
        """Only live work or ownership of a screen selection needs fast polling."""
        return bool(self.job or self.selection or self.capture_ticket)

    def poll(self) -> None:
        """Process only messages for the current capture and task."""
        if self.capture_event and win32.signalled(self.capture_event):
            self.request_capture(shortcut.captures.current())
        # A second Alt+C toggles the picker off. A translation supersedes it
        # even if the reader is waiting for OCR or the model.
        self.check_capture()
        if self.event and win32.signalled(self.event) and not self.selection:
            self.window.show()
        if self.job:
            self.show_progress()
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            if kind in ("result", "preview"):
                self.check_capture()
            if kind == "result":
                self.receive(*value)
            elif kind == "preview":
                self.preview(*value)
            elif kind == "capture":
                self.request_capture(value)
            elif kind == "cancel_picker" and self.selection is value:
                self.end_selection()
        self.check_capture()
        self.window.sync_key()
        self.root.after(ACTIVE_POLL_MS if self.active else IDLE_POLL_MS, self.poll)
