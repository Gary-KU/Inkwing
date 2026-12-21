"""Own toolbar drawing, visible-only pointer tracking, page controls and tooltips."""

import time
import tkinter as tk
from dataclasses import dataclass
from typing import Protocol

from PIL import ImageTk

from inkwing.config import settings, view_modes
from inkwing.config.language import ui
from inkwing.platform import win32
from inkwing.translate.session import TranslationSession
from inkwing.translate.workers import OPTIONS
from inkwing.ui.core.immersive import AutoHide, Fade
from inkwing.ui.core.theme import TRANSPARENT_KEY, ThemeTokens, dpi_scale, px
from inkwing.ui.core.tool_layout import ToolbarLayout, layout
from inkwing.ui.core.toolbar_art import mascot, render, tooltip
from inkwing.ui.overlay import projection as pr
from inkwing.ui.overlay.placement import floating_window, place, workarea


@dataclass(frozen=True, slots=True)
class ToolbarState:
    """Read-only input for a single frame. No view reaches into a sibling widget."""

    notice: str
    hint: str
    retrying: bool
    code_ready: bool
    capture: bool
    menu_open: bool
    dragging: bool
    adjusting: bool
    replacing: bool
    layer_visible: bool
    focus_dark: bool | None


class ToolbarActions(Protocol):
    def toolbar_state(self) -> ToolbarState: ...
    def grab(self, event: tk.Event) -> str | None: ...
    def move(self, event: tk.Event) -> str | None: ...
    def release(self, event: tk.Event | None) -> str | None: ...
    def click(self, event: tk.Event) -> None: ...
    def open_options(self, event: tk.Event) -> str: ...
    def adjust_selection(self, event: tk.Event | None = None) -> str: ...
    def peek(self, on: bool) -> str | None: ...
    def turn_page(self, delta: int) -> str | None: ...
    def animate_layer(self) -> None: ...
    def outside_click(self, x: int, y: int) -> None: ...


class ToolbarView:
    def __init__(
        self, root: tk.Tk, session: TranslationSession, palette: ThemeTokens,
        card_window: tk.Toplevel, actions: ToolbarActions,
    ) -> None:
        self.root, self.session, self.tokens = root, session, palette
        self.card_window, self.actions = card_window, actions
        self.window = bar = floating_window(root)
        self.canvas = canvas = tk.Canvas(bar, bg=TRANSPARENT_KEY, highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        self.tip = floating_window(root)
        self.tip_label = tk.Label(self.tip, borderwidth=0)
        self.tip_label.pack()
        self.tip_target = None
        self.tip_since = 0.0
        self._notice: tuple[str, str, float] | None = None
        self.immersive = settings.read_flag(settings.IMMERSIVE)
        self.bar_fade = Fade(bar)
        self.autohide = AutoHide()
        self._interaction_timer: str | None = None
        self._wink_timer: str | None = None
        self._displayed_tools: ToolbarLayout | None = None
        self._picker_frame: tuple[ToolbarLayout, str, bool] | None = None
        self.mouse_was_down = self.expanded = False
        self.hover = ""
        bar.bind("<Map>", self.toolbar_mapped, add="+")
        bar.bind("<ButtonRelease-3>", self.right_click)
        bar.bind("<Left>", lambda _: actions.turn_page(-1))
        bar.bind("<Right>", lambda _: actions.turn_page(1))
        bar.bind("<KeyPress-space>", lambda _: actions.peek(True))
        bar.bind("<KeyRelease-space>", lambda _: actions.peek(False))
        bar.bind("<FocusOut>", lambda _: actions.peek(False))
        canvas.configure(cursor="hand2")
        canvas.bind("<Motion>", self.over_toolbar)
        canvas.bind("<Leave>", self.over_toolbar)
        canvas.bind("<ButtonPress-1>", self.bar_press)
        canvas.bind("<B1-Motion>", actions.move)
        canvas.bind("<ButtonRelease-1>", actions.release)
        canvas.bind("<MouseWheel>", lambda e: actions.turn_page(-1 if e.delta > 0 else 1))

    def right_click(self, event: tk.Event) -> str:
        if self.session.phase == "run":
            return self.actions.adjust_selection(event)
        return self.actions.open_options(event)

    @property
    def tracking(self) -> bool:
        return self._interaction_timer is not None

    def consume_click(self) -> None:
        self.mouse_was_down = True

    def reset_interaction(self) -> None:
        if self._wink_timer is not None:
            self.root.after_cancel(self._wink_timer)
            self._wink_timer = None
        self._notice = None
        self.tool_hint()
        self.expanded = False
        self.hover = ""

    def set_immersive(self, enabled: bool) -> None:
        self.immersive = enabled
        self.reset_bar()

    def apply_theme(self, palette: ThemeTokens) -> None:
        self.tokens = palette
        self.bar_fade.set(self.bar_opacity())

    def show(self, x: int, y: int, size: tuple[int, int]) -> None:
        place(self.window, x, y, *size)

    def center(self, offset: int) -> tuple[int, int]:
        width = self.tool_layout(compact=False).width
        return (win32.primary_width() - width) // 2, px(offset, self.tool_scale)

    def bar_opacity(self) -> float:
        return self.tokens.overlay_alpha

    def reset_bar(self) -> None:
        self.autohide.reset()
        if self.bar_fade.target != self.bar_opacity() or self.bar_fade.job is not None:
            self.bar_fade.set(self.bar_opacity())

    def bar_press(self, event: tk.Event) -> str | None:
        if self.session.phase == "run":
            return self.actions.grab(event)
        self.actions.click(event)
        return "break"

    @property
    def tool_scale(self) -> float:
        """Read the same DPI scale used for the window and its contents."""
        return dpi_scale(self.root)

    def tool_layout(
        self, *, compact: bool | None = None, message: bool = False, source_line: bool = False,
    ) -> ToolbarLayout:
        """Return geometry for the toolbar, including any active page controls."""
        pages = self.page_controls()
        return layout(
            self.session.phase,
            compact=self.session.compact if compact is None else compact,
            scale=self.tool_scale,
            page_index=pages.index if pages else 0,
            page_count=pages.count if pages else 1,
            ocr=self.session.showing_ocr,
            message=message,
            source_line=source_line,
        )

    def page_controls(self) -> pr.InlinePages | None:
        """Show pagination only for a multi-page inline replacement."""
        if (
            self.session.compact
            and not self.session.showing_ocr
            and self.session.view_mode == view_modes.REPLACE
            and self.session.answer
            and self.session.layers
            and len(self.session.layers) > 3
            and self.session.layers[3].count > 1
        ):
            return self.session.layers[3]

        return None

    def tool_at(self, x: int, y: int | None = None) -> str:
        """Only the exact frame sent to Tk may dispatch an action."""
        row = self._displayed_tools
        return row.hit(x, y) if row else ""

    def bird(self, blink: bool = False, *, state: ToolbarState | None = None) -> None:
        """Refresh the mascot in the current frame without redrawing the rest."""
        # A previous result or blink can still have an eye-open callback in Tk's queue.
        if self.session.phase in ("pick", "waiting") or self._picker_frame is not None:
            return
        row = self._displayed_tools
        if self.session.compact or row is None or row.compact:
            return
        state = state or self.actions.toolbar_state()
        self.canvas.delete("bird")
        mood = (
            "busy"
            if self.session.busy
            else "error"
            if self.session.phase == "run"
            and (state.retrying or any(s in state.hint for s in ("失败", "没看清")))
            else ""
        )
        self.canvas.bird = ImageTk.PhotoImage(mascot(self.tokens.name, blink, mood, row.scale))
        self.canvas.create_image(*row.rect("bird").center, image=self.canvas.bird, tags="bird")

    def toolbar_mapped(self, event: tk.Event) -> None:
        """A real remap resumes input. Zero opacity still permits immersive pointer reveal."""
        if event.widget is not self.window or self.session.phase in ("pick", "waiting"):
            return
        self.ensure_interaction()
        if not self.session.compact and self._wink_timer is None:
            self._wink_timer = self.root.after(2400, self.wink)

    def ensure_interaction(self) -> None:
        """Only track the pointer during a visible or dragged translation session."""
        if (
            self._interaction_timer is None
            and self.session.phase == "run"
            and (self.window.winfo_ismapped() or self.actions.toolbar_state().dragging)
        ):
            self._interaction_timer = self.root.after(45, self.interaction)

    def wink(self) -> None:
        """Schedule a brief blink and return to the current mood."""
        self._wink_timer = None
        if self.session.phase in ("pick", "waiting") or self.session.compact:
            return
        if not self.window.winfo_ismapped():
            return
        self.bird(True)
        self.root.after(130, self.bird)
        self._wink_timer = self.root.after(4100, self.wink)

    def _paint_picker(self) -> None:
        """Keep one static image for the click-through hint, even across a remap."""
        row = self.tool_layout(compact=False)
        key = row, self.tokens.name, self.session.live
        if key == self._picker_frame:
            return
        # Render returns shared cached artwork. Composite only on our private copy.
        image = render(row, self.tokens.name, live=self.session.live).copy()
        bird = mascot(self.tokens.name, False, "", row.scale)
        x, y = row.rect("bird").center
        image.alpha_composite(bird, (round(x - bird.width / 2), round(y - bird.height / 2)))
        photo = ImageTk.PhotoImage(image)
        self.canvas.delete("all")
        self.canvas.frame = None
        self.canvas.toolbar = photo
        self.canvas.create_image(0, 0, image=photo, anchor="nw")
        self._displayed_tools = row
        self._picker_frame = key

    def paint(self) -> None:
        """Render and install a matching pair of toolbar artwork and input geometry."""
        if self.session.phase in ("pick", "waiting"):
            self._paint_picker()
            return
        self._picker_frame = None
        state = self.actions.toolbar_state()
        self.canvas.delete("all")
        waiting = not self.session.refining and (
            self.session.busy or (
                not self.session.answer and state.hint in ("", "读字中…", "翻译中…")
            )
        )
        message = bool(not self.session.answer and not waiting and state.hint)
        source = ""
        sources = self.session.automatic_sources
        if sources and self.session.compact and not self.card_window.winfo_ismapped():
            name = ui(sources[0])
            if len(sources) > 1:
                name += f" +{len(sources) - 1}"
            source = ui("来源 {0}", name)
        row = self.tool_layout(message=message, source_line=bool(source))
        mode = self.session.view_mode
        if self.session.showing_ocr:
            mode = view_modes.CARD if self.session.ocr_card else view_modes.REPLACE
        spinning = (
            row.compact
            and waiting
            and not self.session.live
            and not state.layer_visible
            and not self.card_window.winfo_ismapped()
        )
        self.canvas.frame = int(time.monotonic() * 8) % 8 if spinning else None
        image = render(
            row,
            self.tokens.name,
            hover=self.hover,
            expanded=self.expanded,
            lang=OPTIONS[self.session.direction][0],
            live=self.session.live,
            paused=self.session.paused,
            locked=self.session.locked,
            status=state.hint,
            available=state.code_ready,
            mode=mode,
            waiting=waiting,
            focus_dark=state.focus_dark,
            capture=state.capture,
            copied=state.notice == ui("已复制 ✓"),
            frame=self.canvas.frame,
            refining=self.session.refining,
            source=source,
        )
        self.canvas.toolbar = ImageTk.PhotoImage(image)
        self.canvas.create_image(0, 0, image=self.canvas.toolbar, anchor="nw")
        self._displayed_tools = row
        self.bird(state=state)

    def over_toolbar(self, event: tk.Event) -> None:
        """Only the home toolbar handles Tk hover events directly."""
        if self.session.phase != "idle":
            return
        target = self.tool_at(event.x, event.y) if event.type != tk.EventType.Leave else ""
        if self.hover != target:
            self.hover = target
            self.paint()

    def notice(self, tool: str, text: str) -> None:
        self._notice = tool, text, time.monotonic() + 3.0
        self.tool_hint(tool)

    def tool_hint(self, tool: str = "", state: ToolbarState | None = None) -> None:
        """Delay the tooltip until the pointer rests over one rendered tool."""
        state = state or self.actions.toolbar_state()
        target = None
        notice = self._notice
        if notice and time.monotonic() >= notice[2]:
            self._notice = notice = None
        if notice:
            tool = notice[0]
        if (
            tool
            and self.window.winfo_ismapped()
            and self._displayed_tools is not None
            and self.session.compact
            and not state.dragging
            and not state.adjusting
            and not state.menu_open
        ):
            label = notice[1] if notice and self._displayed_tools.hint(tool) else self._displayed_tools.hint(
                tool,
                live=self.session.live,
                paused=self.session.paused,
                capture=state.capture,
                copied=state.notice == ui("已复制 ✓"),
                waiting=self.session.busy,
                refining=self.session.refining,
            )
            if label:
                target = (
                    tool,
                    label,
                    win32.window_rect(self.window),
                    state.focus_dark if state.focus_dark is not None else self.tokens.dark,
                )
        if self.tip_target != target:
            self.tip.withdraw()
            self.tip_target = target
            self.tip_since = time.monotonic()
        if not target or self.tip.winfo_ismapped() or (
            notice is None and time.monotonic() - self.tip_since < 0.38
        ):
            return
        tool, label, rect, is_dark = target
        row = self._displayed_tools
        image = tooltip(label, is_dark, row.scale)
        x, y = row.tip_position(
            tool, image.size, rect, workarea(rect), above=self.card_window.winfo_ismapped()
        )
        self.tip_label.image = ImageTk.PhotoImage(image)
        self.tip_label.configure(image=self.tip_label.image)
        self.tip.update_idletasks()
        hwnd = win32.get_hwnd(self.tip)
        win32.click_through(hwnd)
        place(self.tip, x, y, *image.size)
        win32.set_capture(win32.get_hwnd(self.tip), include=state.capture)

    def animate_progress(self, state: ToolbarState) -> None:
        """Animate either the toolbar or the progress panel while a request runs."""
        if not self.session.busy or not self.session.compact:
            return
        if not state.layer_visible:
            if (
                not self.session.live
                and not self.card_window.winfo_ismapped()
                and self.canvas.frame != int(time.monotonic() * 8) % 8
            ):
                self.paint()
            return
        self.actions.animate_layer()

    def interaction(self) -> None:
        """Poll pointer transitions across the toolbar, card and click-through regions."""
        self._interaction_timer = None
        self.ensure_interaction()
        if self._interaction_timer is None:
            return
        state = self.actions.toolbar_state()
        x, y = self.root.winfo_pointerxy()
        down = bool(win32.button_down())
        left, top, right, bottom = bar_rect = win32.window_rect(self.window)
        if self.immersive and state.replacing:
            hold = bool(self.session.locked or state.dragging or state.menu_open or state.notice)
            visible = self.autohide.visible(self.session.region, bar_rect, x, y, hold)
            self.bar_fade.set(self.bar_opacity() if visible else 0.0, 0.15)
        over = self.window.winfo_ismapped() and left <= x < right and top <= y < bottom
        around = over
        if not around and self.card_window.winfo_ismapped():
            card_left, card_top, card_right, card_bottom = win32.window_rect(self.card_window)
            around = (card_left <= x < card_right and card_top <= y < card_bottom) or (
                left <= x < right and bottom <= y < card_top
            )
        hovered = self.tool_at(x - left, y - top) if over else ""
        if (self.expanded, self.hover) != (around, hovered):
            self.expanded = around
            self.hover = hovered
            self.paint()
        self.animate_progress(state)
        self.tool_hint(hovered if not down else "", state)
        if (
            down
            and not self.mouse_was_down
            and not around
            and not state.dragging
            and not state.adjusting
        ):
            self.actions.outside_click(x, y)
        self.mouse_was_down = down
