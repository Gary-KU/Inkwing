"""Move the toolbar and result card as a unit without transferring their widget state."""

import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass

from crow_overlay_app.platform import win32
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.ui.overlay.placement import dock, workarea


@dataclass(slots=True)
class _Press:
    """The initial point is also the hit target for a click without movement."""

    owner: tk.Misc
    x: int
    y: int
    left: int
    top: int
    point: tuple[int, int]
    moved: bool = False


class PanelDrag:
    def __init__(
        self, root: tk.Tk, session: TranslationSession, bar: tk.Toplevel, card: tk.Toplevel,
        canvas: tk.Canvas, *, bar_size: Callable[[], tuple[int, int]], gap: Callable[[], int],
        is_body: Callable[[tk.Misc], bool], click: Callable[[tk.Event], None],
        consume_click: Callable[[], None],
    ) -> None:
        self.root, self.session = root, session
        self.bar, self.card, self.canvas = bar, card, canvas
        self.bar_size, self.gap = bar_size, gap
        self.is_body, self.click, self.consume_click = is_body, click, consume_click
        self._drag: _Press | None = None

    @property
    def active(self) -> bool:
        return self._drag is not None

    def grab(self, event: tk.Event) -> str | None:
        if self.session.phase != "run" or (self.is_body(event.widget) and event.state & 1):
            return
        if self._drag:
            self.release(None)
        self._drag = _Press(
            event.widget,
            event.x_root,
            event.y_root,
            win32.window_rect(self.card if self.card.winfo_ismapped() else self.bar)[0],
            win32.window_rect(self.bar)[1],
            (event.x, event.y),
        )
        event.widget.grab_set()
        if self.is_body(event.widget):
            event.widget.focus_set()
        self.root.after(15, self.follow, self._drag)
        return "break"

    def shift(self, x: int, y: int) -> None:
        if not self._drag or not self.session.region:
            return
        press = self._drag
        dx, dy = x - press.x, y - press.y
        if not press.moved and max(abs(dx), abs(dy)) < 5:
            return
        press.moved = True
        visible = self.card.winfo_ismapped()
        bar_w, bar_h = self.bar_size()
        width, height = bar_w, bar_h
        if visible:
            left, top, right, bottom = win32.window_rect(self.card)
            width, height = right - left, bottom - top + bar_h + self.gap()
        target_x, target_y = dock(
            self.session.region, width, height, workarea((x, y, x + 1, y + 1)),
            (press.left + dx, press.top + dy),
        )
        self.session.pinned = (target_x, target_y)
        for window, new_x, new_y in (
            (self.bar, target_x + (width - bar_w) // 2, target_y),
            (self.card, target_x, target_y + bar_h + self.gap()),
        ):
            if window == self.card and not visible:
                continue
            window.geometry(f"+{new_x}+{new_y}")
            win32.move(win32.get_hwnd(window), new_x, new_y)

    def follow(self, state: _Press) -> None:
        if self._drag is not state:
            return
        if not win32.button_down():
            if state.moved:
                self.release(None)
            return
        self.shift(*self.root.winfo_pointerxy())
        self.root.after(15, self.follow, state)

    def move(self, event: tk.Event) -> str | None:
        if self._drag:
            self.shift(event.x_root, event.y_root)
            return "break"

    def release(self, event: tk.Event | None) -> str | None:
        if not self._drag:
            return
        if event:
            self.shift(event.x_root, event.y_root)
        press = self._drag
        owner = press.owner
        self._drag = None
        self.consume_click()
        if owner.grab_current() == owner:
            owner.grab_release()
        if not press.moved and event and owner == self.canvas:
            event.x, event.y = press.point
            self.click(event)
        return "break"
