"""Coordinate the translation session, input ownership and Tk views."""

import queue
import re
import sys
import tkinter as tk
from collections.abc import Callable

from inkwing.config import settings, view_modes
from inkwing.config.language import ui
from inkwing.paths import CODE_ENTRY
from inkwing.platform import launcher, sound, wheel, win32
from inkwing.platform import shortcut as crow_shortcut
from inkwing.platform.hotkeys import (
    CODE,
    ESCAPE,
    LIVE,
    SINGLE,
    HotkeyCoordinator,
    StartupSignal,
)
from inkwing.translate import engine as tr
from inkwing.translate import custom, refine_pack
from inkwing.translate.session import TranslationSession
from inkwing.translate.workers import WorkerPool
from inkwing.ui.core.theme import px, save_theme, theme_name, tokens
from inkwing.ui.dialogs.glossary import GlossaryDialog
from inkwing.ui.dialogs.refine_setup import RefineSetup
from inkwing.ui.dialogs.translator import TranslatorSettings
from inkwing.ui.host import AppHost
from inkwing.ui.overlay.actions import OverlayMenus
from inkwing.ui.overlay.card import ResultCardView
from inkwing.ui.overlay.drag import PanelDrag
from inkwing.ui.overlay.flow import TranslationFlow
from inkwing.ui.overlay.panels import PanelLayout
from inkwing.ui.overlay.policy import OverlayPolicy
from inkwing.ui.overlay.selection import SelectionPicker
from inkwing.ui.overlay.surface import OverlaySurface
from inkwing.ui.overlay.toolbar import ToolbarState, ToolbarView

IDLE_KEY_MS = 32
ACTIVE_KEY_MS = 10


class OverlayController:
    """Own the session and resolve cross-view actions on the Tk thread."""

    def __init__(
        self,
        root: tk.Tk,
        *,
        captures: crow_shortcut.CaptureSwitch,
        session: TranslationSession,
        workers: WorkerPool,
        policy: OverlayPolicy = OverlayPolicy(),
        wheel_lock: wheel.WheelLock | None = None,
    ) -> None:
        self.root, self.session, self.policy = root, session, policy
        self.workers, self.captures = workers, captures
        self.hotkeys: HotkeyCoordinator | None = None
        self.keys = queue.Queue()
        self._escape_active = False
        self.result_listener: Callable[[str, str], None] | None = None
        self.translator_settings: TranslatorSettings | None = None
        self.glossary_dialog: GlossaryDialog | None = None
        self.refine_setup: RefineSetup | None = None
        self._restore_home_after_settings = False
        self.code_ready = CODE_ENTRY.is_file() or getattr(sys, "frozen", False)
        self.palette = tokens(theme_name())
        self.host = AppHost(
            root, root.quit, busy=lambda: session.phase != "idle" or self.menus.visible()
        )
        self.card = ResultCardView(root, session, self.palette, self)
        self.toolbar = ToolbarView(root, session, self.palette, self.card.window, self)
        bar = self.toolbar.window
        self.picker = SelectionPicker(root, session, bar, self.palette, self)
        self.surface = OverlaySurface(
            root, session, self.palette, policy, self, self.keys,
            (bar, self.card.window), wheel_lock if wheel_lock is not None else wheel.WheelLock(),
        )
        for window in (bar, self.card.window, self.picker.window, self.surface.window, self.surface.rim):
            window.bind("<Escape>", self.cancel_selection, add="+")
        self.drag = PanelDrag(
            root, session, bar, self.card.window, self.toolbar.canvas,
            bar_size=lambda: self.toolbar.tool_layout().size, gap=lambda: self.card_gap,
            is_body=self.card.is_body, click=self.click, consume_click=self.toolbar.consume_click,
        )
        self.flow = TranslationFlow(root, session, workers, self.surface, self.toolbar, self.card, self)
        self.panels = PanelLayout(
            session, self.toolbar, self.card, self.surface, pending_note=self.flow.pending_note,
            paint=self.paint, can_focus=self.can_focus_card,
        )
        self.menus = OverlayMenus(
            root, self.host, session, workers, policy, self.toolbar, self.surface, self.card, self
        )

    @property
    def appearance(self) -> str:
        return self.palette.name

    def apply_theme(self, name: str) -> None:
        self.palette = tokens(name)
        for view in (self.picker, self.toolbar, self.surface, self.card):
            view.apply_theme(self.palette)
        self.paint()

    def home(self) -> None:
        self.panels.position(*self.toolbar.center(60))
        self.paint()

    def show_picker_hint(self) -> None:
        self.toolbar.reset_bar()
        self.paint()
        self.panels.position(*self.toolbar.center(38))

    def hint_tool(self, x: int, y: int) -> str:
        return self.toolbar.tool_at(x, y)

    def toolbar_state(self) -> ToolbarState:
        return ToolbarState(
            notice=self.card.notice, hint=self.session.hint, retrying=bool(self.flow.retry_at),
            code_ready=self.code_ready, capture=self.surface.capture_enabled,
            menu_open=self.menus.visible(), dragging=self.drag.active,
            adjusting=self.surface.resizing, replacing=self.surface.replacing(),
            layer_visible=self.surface.visible(), focus_dark=self.surface.focus_dark,
        )

    def paint(self, msg: str | None = None) -> None:
        if msg is not None:
            self.session.hint = msg
        self.toolbar.paint()
        self.card.sync_controls()

    def card_width(self) -> int:
        return self.toolbar.tool_layout().width

    def place_card(self, width: int, height: int) -> None:
        self.panels.place_card(width, height, self.card_gap)

    def can_focus_card(self) -> bool:
        return self.policy.focus and not self.menus.visible() and self.settings_dialog is None

    def wait_view(self) -> None:
        self.session.compact = True
        self.surface.wait()
        self.card.hide()
        self.panels.dock_bar()

    def show_failure(self, note: str) -> None:
        self.card.hide()
        self.surface.hide_layer()
        self.panels.dock_bar()
        self.paint(note)

    def restart(self, box: win32.Rect) -> None:
        self.stop(keep_capture=True)
        self.start(box)

    def adjust_selection(self, event: tk.Event | None = None) -> str:
        """Keep the capture ticket while changing the active selection's bounds."""
        if (
            self.session.phase == "run" and self.session.region and not self.surface.resizing
            and self.current_translation() and self.settings_dialog is None
            and not self.card.history_visible()
        ):
            self.consume_click()
            self.menus.close()
            self.pause_for_resize()
            self.card.hide()
            self.surface.edit_bounds(self.session.region)
        return "break"

    def pause_for_resize(self) -> None:
        self.flow.invalidate()
        self.toolbar.window.withdraw()

    def grab(self, event: tk.Event) -> str | None:
        return self.drag.grab(event)

    def move(self, event: tk.Event) -> str | None:
        return self.drag.move(event)

    def release(self, event: tk.Event | None) -> str | None:
        return self.drag.release(event)

    def consume_click(self) -> None:
        self.toolbar.consume_click()

    def reset_bar(self) -> None:
        self.toolbar.reset_bar()

    def animate_layer(self) -> None:
        self.surface.animate_progress()

    def outside_click(self, x: int, y: int) -> None:
        if (
            not self.surface.contains(x, y)
            and not self.surface.capture_enabled
            and not self.session.live
            and not self.session.locked
            and self.policy.dismiss_on_click
            and not self.menus.visible()
            and self.settings_dialog is None
            and not self.card.history_visible()
        ):
            self.stop()

    def lift_menu(self) -> None:
        self.menus.lift()

    def open_options(self, event: tk.Event) -> str:
        return self.menus.open_options(event)

    def view_menu(self) -> None:
        self.menus.view_menu()

    def term_menu(self, event: tk.Event, text: str, *, source: bool) -> str:
        return self.menus.term_menu(event, text, source=source)

    def engine_popup(self) -> None:
        self.menus.engine_popup()

    def choose(self, index: int) -> None:
        self.flow.choose(index)

    def toggle_capture(self) -> None:
        self.surface.change_capture(not self.surface.capture_enabled)

    def on_result(self, text: str, note: str) -> None:
        """One quiet cue per successful command, or the first result of a live selection."""
        if text and not note:
            self.session.result_ready = True
        self.surface.refresh_scroll()
        if self.result_listener is not None:
            self.result_listener(text, note)
            return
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
            if self.menus.visible():
                self.root.after(900, self.hide_home)
            else:
                self.toolbar.window.withdraw()

    def refresh_appearance(self, name: str) -> None:
        if self.appearance == name:
            return
        if self.drag.active or self.session.phase == "pick":
            self.root.after(200, lambda: self.refresh_appearance(theme_name()))
            return
        self.apply_theme(name)

    @property
    def card_gap(self) -> int:
        return px(self.palette.size.card_gap, self.toolbar.tool_scale)

    def start_hotkeys(self) -> bool:
        self.hotkeys = HotkeyCoordinator(self.captures, self.keys)
        return self.hotkeys.start()

    def poll_keys(self) -> None:
        """Discard out-of-order keyboard events before changing capture ownership."""
        try:
            self.dispatch_keys()
        finally:
            active = self.session.phase != "idle" or self.session.capture_ticket is not None
            if self.hotkeys and active != self._escape_active:
                self.hotkeys.set_active(active)
                self._escape_active = active
            self.root.after(ACTIVE_KEY_MS if active else IDLE_KEY_MS, self.poll_keys)

    def dispatch_keys(self) -> None:
        if self.session.capture_ticket and not self.current_translation():
            self.stop(keep_settings=True)
        while not self.keys.empty():
            item = self.keys.get()
            if isinstance(item, wheel.SelectionDismiss):
                if self.session.phase == "run" and self.surface.owns_dismiss(item):
                    self.stop(keep_settings=True)
                continue
            if isinstance(item, wheel.SelectionAdjust):
                if self.surface.owns_dismiss(item.owner):
                    self.adjust_selection()
                continue
            if isinstance(item, wheel.SelectionScrolled):
                if (
                    self.session.phase == "run" and self.surface.owns_dismiss(item.owner)
                    and not self.surface.resizing
                    and self.surface.effective_scroll_mode == settings.SCROLL_ALLOW
                ):
                    self.flow.source_scrolled()
                continue
            if isinstance(item, wheel.InlineClick):
                if self.surface.owns(item):
                    self.finish_inline()
                continue
            key, ticket = item if isinstance(item, tuple) else (item, None)
            if ticket is not None and ticket != self.captures.current():
                continue
            if key == ESCAPE:
                self.cancel_selection()
            elif key in (SINGLE, LIVE):
                self.begin(key == LIVE, ticket)
            elif key == CODE:
                self.open_code(True, ticket)

    def cancel_selection(self, event: tk.Event | None = None) -> str:
        """Handle the global Escape and the focused Tk fallback in the same order."""
        if self.settings_dialog is not None:
            self.settings_dialog.close()
        elif self.menus.visible():
            self.menus.back()
        elif self.session.phase in ("waiting", "pick", "run"):
            self.stop()
        elif event is None and not crow_shortcut.cancel_code_picker():
            self.stop()
        return "break"

    def current_translation(self) -> bool:
        return self.session.capture_ticket == self.captures.current() and (
            self.session.phase != "run" or not self.surface.left_source()
        )

    def stop(
        self, idle: bool = False, keep_capture: bool = False, *, keep_settings: bool = False
    ) -> None:
        """Dismiss the entire selection and invalidate outstanding work."""
        if not keep_settings and self.settings_dialog is not None:
            self.settings_dialog.close()
        self.surface.release_selection()
        self.toolbar.reset_interaction()
        self.menus.close()
        self.session.compact = False
        self.session.ocr_card = False
        self.session.refined = False
        self.session.source_moved = False
        self.session.result_ready = False
        self.session.layers = None
        if self.drag.active:
            self.release(None)
        self.session.peeking = False
        self.card.quiet()
        self.session.cached = None
        self.session.original = ""
        self.picker.end_pick()
        self.flow.invalidate()
        self.session.region = None
        self.session.busy = False
        self.session.phase = "idle"
        self.session.answer = ""
        self.session.providers = ()
        self.card.hide()
        self.surface.hide_layer()
        self.toolbar.window.withdraw()
        if not keep_capture:
            self.session.capture_ticket = None
            self.captures.release()
        if idle:
            self.home()

    def begin(self, mode: bool, ticket: int | None = None) -> None:
        """Replace any existing session, then wait for the desktop capture mutex."""
        if ticket is None:
            ticket = self.captures.request(False)
        if ticket is None or ticket != self.captures.current():
            return
        self.stop()
        self.session.live = mode
        self.session.phase = "waiting"
        self.session.capture_ticket = ticket
        self.start_picker(self.session.epoch)
        self.workers.prepare_translation(self.session.engine)

    def start_picker(self, token: int) -> None:
        if token != self.session.epoch or self.session.phase != "waiting":
            return
        if not self.current_translation():
            self.stop()
            return
        if not self.captures.acquire(self.session.capture_ticket):
            self.root.after(10, self.start_picker, token)
            return
        self.session.phase = "pick"
        self.flow.ensure_result_poll()
        self.surface.prepare_selection()
        self.picker.show()

    def start(self, box: win32.Rect) -> None:
        self.session.pinned = self.session.pinned if self.session.locked else None
        self.session.cached = None
        self.session.original = ""
        self.picker.end_pick()
        self.session.region = box
        self.session.phase = "run"
        self.session.first_result_seen = False
        self.flow.ensure_result_poll()
        self.session.paused = False
        self.session.show = True
        self.session.last = None
        # Resolve the original window after removing the picker and before placing any HUD.
        self.surface.select(box)
        self.wait_view()
        self.toolbar.ensure_interaction()
        self.paint("读字中…")
        self.root.after(32, self.flow.scan, self.session.epoch)

    def finish_inline(self) -> str:
        if (
            self.session.phase == "run"
            and self.session.show
            and not self.session.peeking
            and self.surface.replacing()
            and self.current_translation()
            and not self.drag.active
            and not self.surface.resizing
            and not self.menus.visible()
            and self.settings_dialog is None
            and not self.card.history_visible()
        ):
            self.stop()
        return "break"

    def display(self) -> None:
        self.panels.display()

    def pin(self) -> None:
        self.panels.pin()

    def compare(self) -> None:
        self.panels.compare()

    def peek(self, on: bool) -> str:
        return self.panels.peek(on)

    def turn_page(self, delta: int) -> str | None:
        return self.panels.turn_page(delta)

    def choose_theme(self, name: str) -> None:
        """Save a theme choice before applying it to the current windows."""
        try:
            save_theme(name)
        except OSError:
            from tkinter import messagebox

            messagebox.showwarning(ui("墨翎"), ui("无法保存外观设置。"), parent=self.toolbar.window)
            return
        self.apply_theme(name)

    def open_code(self, capture: bool = False, ticket: int | None = None) -> None:
        """Resolve the capture race before handing off to the separate reader process."""
        if capture:
            if ticket is None:
                ticket = self.captures.request(True)
            if ticket is None or ticket != self.captures.current():
                return
            self.stop()
        else:
            if self.settings_dialog is not None:
                self.settings_dialog.close()
            if self.session.phase == "run" and self.session.view_mode == view_modes.DUAL:
                # Keep live translations running without shading the code reader.
                self.surface.suppress_shade()
        try:
            if capture:
                launcher.capture_code(ticket)
            else:
                launcher.show_app(code=True)
        except OSError:
            from tkinter import messagebox

            messagebox.showerror(
                ui("墨翎"), ui("无法启动代码解读，请检查安装目录。"), parent=self.toolbar.window
            )

    def click(self, event: tk.Event) -> None:
        tool = self.toolbar.tool_at(event.x, event.y)
        if tool in view_modes.MODES:
            self.switch_view(tool)
        elif tool in ("prev", "next"):
            self.turn_page(-1 if tool == "prev" else 1)
        elif tool == "capture":
            self.toggle_capture()
        elif tool == "refine":
            self.refine_current()
        elif tool == "copy" and self.session.answer:
            self.card.copy_text(self.session.answer)
        elif tool == "close":
            if self.session.phase == "idle":
                self.toolbar.window.withdraw()
            else:
                self.stop()
        elif tool in ("bird", "menu"):
            self.open_options(event)
        elif tool == "history":
            self.card.recent()
        elif tool == "code" and self.code_ready:
            if self.session.phase == "idle":
                self.toolbar.window.withdraw()
            self.open_code(True)
        elif tool in ("single", "live"):
            self.begin(tool == "live")
        elif tool == "lang":
            self.menus.language_menu()
        elif tool == "swap":
            self.swap()
        elif tool == "retry":
            if not self.session.live and self.session.busy:
                return
            if not self.session.live and self.session.cached:
                self.choose(self.session.direction)
                return
            self.session.paused = not self.session.paused if self.session.live else False
            self.flow.invalidate()
            self.session.busy = False
            self.session.last = None
            self.paint("")
            if self.session.paused and not self.session.answer:
                self.wait_view()
                self.paint()
            if not self.session.paused:
                self.flow.scan(self.session.epoch)
        elif tool == "pin":
            self.pin()

    def change_engine(self, name: str) -> None:
        self.toolbar.consume_click()
        if name == tr.CUSTOM and not self.workers.service:
            self.open_translator()
            return
        if name == self.session.engine:
            if self.session.phase == "run" and self.session.cached and not self.session.busy:
                self.choose(self.session.direction)
            return
        try:
            if self.policy.persist:
                tr.save_engine(name)
        except OSError:
            self.card.show_tip(ui("无法保存引擎设置"))
            return
        self.flow.activate_engine(name)

    @property
    def settings_dialog(self) -> TranslatorSettings | GlossaryDialog | RefineSetup | None:
        """Keep a single settings owner so a second request cannot discard an edit."""
        return self.glossary_dialog or self.translator_settings or self.refine_setup

    def refine_feedback(self, note: str) -> None:
        self.toolbar.notice("refine", ui(note))

    def scroll_feedback(self) -> None:
        self.toolbar.notice(view_modes.CARD, ui("页面已滚动，点击卡片查看结果"))

    def _suspend_results(self) -> None:
        self._restore_home_after_settings = self.panels.suspend()

    def _show_results_after_settings(self, *, home: bool = False) -> None:
        if self.settings_dialog is not None:
            return
        if self.session.phase == "run":
            if self.session.answer or self.flow.pending_note():
                self.display()
            else:
                self.wait_view()
                self.paint()
        elif home and self.session.phase == "idle":
            self.home()

    def _restore_results(self) -> None:
        self.panels.suspended = False
        epoch = self.session.epoch
        home = self._restore_home_after_settings
        self._restore_home_after_settings = False

        def restore() -> None:
            if self.session.epoch == epoch:
                self._show_results_after_settings(home=home)

        self.root.after_idle(restore)

    def _model_setup(self, ready: Callable[[], None]) -> None:
        self._suspend_results()
        self.refine_setup = RefineSetup(
            self.root, self.appearance, on_ready=ready, on_close=self.refine_setup_closed
        )

    def refine_current(self) -> None:
        """Reuse the exact selection, even across the initial download dialog."""
        self.toolbar.consume_click()
        if self.session.refining:
            self.flow.refine()
            return
        if self.settings_dialog is not None:
            self.settings_dialog.present()
            return
        if refine_pack.installed():
            if self.session.cached is not None:
                self.flow.refine()
            else:
                if self.session.phase == "run":
                    self.refine_feedback("等待识别完成再精译")
                else:
                    from tkinter import messagebox

                    messagebox.showinfo(ui("本机长文精译"), ui("本机精译已就绪，框选后点击 ✦。"),
                                        parent=self.toolbar.window)
            return
        ticket = self.session.epoch
        snapshot = self.session.cached

        def ready() -> None:
            if self.session.accepts(ticket) and self.session.cached is not None:
                if snapshot is None or self.session.cached is snapshot:
                    self._show_results_after_settings()
                    self.flow.refine()
                else:
                    self.refine_feedback("本机精译已就绪")

        self._model_setup(ready)

    def refine_setup_closed(self) -> None:
        self.refine_setup = None
        self._restore_results()

    def set_auto_refine(self, enabled: bool) -> None:
        """Apply the opt-in to future single selections and honor first-use consent."""
        if not self.policy.persist:
            return
        if enabled and not refine_pack.installed():
            if self.settings_dialog is not None:
                self.settings_dialog.present()
            else:
                self._model_setup(lambda: self.set_auto_refine(True))
            return
        try:
            settings.write_flag(settings.AUTO_REFINE, enabled)
        except OSError:
            self.option_warning()

    def open_glossary(self, *, source: str = "", target: str = "", keep: bool = False) -> None:
        if self.settings_dialog is not None:
            self.settings_dialog.present()
            return
        self._suspend_results()
        self.glossary_dialog = GlossaryDialog(
            self.root, self.appearance, self.workers.glossary,
            on_apply=self.workers.set_glossary, on_close=self.glossary_closed,
            source=source, target=target, keep=keep,
        )

    def glossary_closed(self) -> None:
        self.glossary_dialog = None
        self._restore_results()

    def set_custom_refinement(self, enabled: bool) -> None:
        """Opt the configured LLM into future technical selections only."""
        profile = self.workers.service
        if enabled and (profile is None or profile.kind not in custom.LLM_KINDS):
            return
        try:
            if self.policy.persist:
                settings.write_flag(settings.TECH_CUSTOM_FIRST, enabled)
        except OSError:
            self.option_warning()

    def set_tech_online(self, enabled: bool) -> None:
        """Apply only to future automatic requests, never resend the active selection."""
        try:
            if self.policy.persist:
                settings.write_flag(settings.TECH_ONLINE, enabled)
        except OSError:
            self.option_warning()

    def open_translator(self) -> None:
        if self.settings_dialog is not None:
            self.settings_dialog.present()
            return
        self._suspend_results()
        self.translator_settings = TranslatorSettings(
            self.root, self.appearance,
            service=self.workers.service,
            persist=self.policy.persist,
            selected=bool(self.session.region),
            current_engine=lambda: self.session.engine,
            on_apply=self.use_service,
            on_close=self.translator_closed,
        )

    def translator_closed(self) -> None:
        self.translator_settings = None
        self._restore_results()

    def use_service(self, profile: custom.Service) -> None:
        self.workers.service = profile
        self.flow.activate_engine(tr.CUSTOM)

    def set_scroll_mode(self, mode: str, *, waiting: bool = False) -> None:
        if mode not in settings.SCROLL_MODES:
            return
        try:
            if self.policy.persist:
                key = settings.WAIT_SCROLL_MODE if waiting else settings.SCROLL_MODE
                settings.write_choice(key, mode, settings.SCROLL_MODES)
        except OSError:
            self.option_warning()
            return
        self.surface.set_scroll(mode, waiting=waiting)

    def toggle_immersive(self) -> None:
        enabled = not self.toolbar.immersive
        try:
            if self.policy.persist:
                settings.write_flag(settings.IMMERSIVE, enabled)
        except OSError:
            self.option_warning()
            return
        self.toolbar.set_immersive(enabled)

    def option_warning(self) -> None:
        from tkinter import messagebox

        messagebox.showwarning(
            ui("墨翎"), ui("无法保存选项，已保留原来的设置。"), parent=self.toolbar.window
        )

    def switch_view(self, name: str) -> None:
        self.surface.allow_focus()
        self.toolbar.consume_click()
        if self.session.showing_ocr:
            if name in (view_modes.REPLACE, view_modes.CARD):
                self.session.ocr_card = name == view_modes.CARD
                self.display()
            return
        if self.policy.persist:
            try:
                view_modes.save(name)
            except OSError:
                return
        self.session.view_mode = name
        self.session.show = True
        self.session.peeking = False
        if self.session.answer and self.session.layers:
            self.display()
        elif (
            self.session.phase == "run"
            and self.flow.pending_note()
            and (self.session.view_mode != view_modes.REPLACE or not self.session.busy)
        ):
            self.display()
        elif self.session.phase == "run" and self.session.busy:
            self.wait_view()
        self.paint()

    def swap(self) -> None:
        i = {1: 2, 2: 1, 3: 4, 4: 3}.get(self.session.direction)
        if not i:
            i = 1 if re.search("[一-鿿]", self.session.original) else 2
        self.choose(i)
