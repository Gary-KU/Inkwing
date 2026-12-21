"""Own the full-desktop picker. Ticket arbitration stays in the coordinator."""

import tkinter as tk
from typing import Protocol

from inkwing.platform import shortcut as crow_shortcut
from inkwing.platform import win32
from inkwing.translate.session import TranslationSession
from inkwing.ui.core.theme import WHITE, ThemeTokens, dpi_scale, px
from inkwing.ui.overlay.placement import inside, place


class PickerActions(Protocol):
    def current_translation(self) -> bool: ...
    def start(self, box: win32.Rect) -> None: ...
    def stop(self) -> None: ...
    def show_picker_hint(self) -> None: ...
    def hint_tool(self, x: int, y: int) -> str: ...


class SelectionPicker:
    """Keep the hint above the input canvas without stealing its pointer grab."""

    def __init__(
        self, root: tk.Tk, session: TranslationSession, hint: tk.Toplevel,
        palette: ThemeTokens, actions: PickerActions,
    ) -> None:
        self.root, self.session, self.actions = root, session, actions
        self.hint = hint
        self.tokens = palette
        self.origin = (0, 0)
        self.window = tk.Toplevel(self.root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.configure(bg=self.tokens.selector)
        self.window.attributes("-topmost", True)
        self.window.attributes("-alpha", 0.29)
        self.canvas = tk.Canvas(
            self.window, bg=self.tokens.selector, cursor="crosshair", highlightthickness=0
        )
        self.canvas.pack(fill="both", expand=True)
        self.anchor = None
        self.canvas.bind("<ButtonPress-1>", self.down)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.up)
        self.window.bind("<Button-3>", self.reset_drag)

    def apply_theme(self, palette: ThemeTokens) -> None:
        self.tokens = palette
        self.window.configure(bg=palette.selector)
        self.canvas.configure(bg=palette.selector)

    def show(self) -> None:
        left, top, width, height = win32.virtual_screen()
        self.origin = (left, top)
        self.canvas.delete("all")
        place(self.window, left, top, width, height)
        win32.activate_picker(win32.get_hwnd(self.window), left, top, width, height)
        self.canvas.focus_force()
        self._show_hint()
        self.root.after(16, self.guard_picker, self.session.epoch)

    def _show_hint(self) -> None:
        """Restore the same input policy after a short drag remaps the hint."""
        self.actions.show_picker_hint()
        win32.click_through(win32.get_hwnd(self.hint))
        self.raise_picker()

    def has_grab(self) -> bool:
        return self.canvas.grab_current() == self.canvas

    def raise_picker(self) -> None:
        """Restore the input layer without briefly shading the visible hint."""
        if not self.window.winfo_ismapped():
            return
        picker = win32.get_hwnd(self.window)
        if self.hint.winfo_ismapped():
            hint = win32.get_hwnd(self.hint)
            win32.raise_window(hint)
            win32.raise_window(picker, behind=hint)
        else:
            win32.raise_window(picker)

    def guard_picker(self, token: int) -> None:
        if self.session.phase != "pick" or token != self.session.epoch:
            return
        if not self.actions.current_translation():
            self.actions.stop()
            return
        if crow_shortcut.picker_obscured(win32.get_hwnd(self.window), win32.get_hwnd(self.hint)):
            self.raise_picker()
        self.root.after(30, self.guard_picker, token)

    def end_pick(self) -> None:
        self.anchor = None
        if self.canvas.grab_current() == self.canvas:
            self.canvas.grab_release()
        if self.session.phase == "pick":
            win32.clear_picker(win32.get_hwnd(self.window))
        self.window.withdraw()
        if self.session.phase == "pick":
            handle = win32.get_hwnd(self.hint)
            win32.click_through(handle, False)

    def down(self, event: tk.Event) -> None:
        if self.session.phase != "pick":
            return
        if (
            inside(self.hint, event.x_root, event.y_root)
            and self.actions.hint_tool(
                event.x_root - win32.window_rect(self.hint)[0],
                event.y_root - win32.window_rect(self.hint)[1],
            )
            == "close"
        ):
            self.actions.stop()
            return
        self.canvas.grab_set()
        self.anchor = (event.x_root, event.y_root)
        self.hint.withdraw()

    def drag(self, event: tk.Event) -> None:
        if self.session.phase != "pick" or not self.anchor:
            return
        self.canvas.delete("all")
        self.canvas.create_rectangle(
            self.anchor[0] - self.origin[0],
            self.anchor[1] - self.origin[1],
            event.x_root - self.origin[0],
            event.y_root - self.origin[1],
            outline=self.tokens.mark,
            fill=WHITE,
            width=px(3, dpi_scale(self.root)),
        )

    def reset_drag(self, event: tk.Event | None = None) -> str:
        if self.session.phase == "pick" and self.anchor is not None:
            self.anchor = None
            if self.has_grab():
                self.canvas.grab_release()
            self.canvas.delete("all")
            self._show_hint()
        return "break"

    def up(self, event: tk.Event) -> None:
        if self.session.phase != "pick" or not self.anchor:
            return
        if not self.actions.current_translation():
            self.actions.stop()
            return
        start_x, start_y = self.anchor
        x, y = event.x_root, event.y_root
        if abs(start_x - x) < 24 or abs(start_y - y) < 12:
            # A tap or a very short drag shouldn't let the next click hit the desktop.
            self.reset_drag()
            return
        self.actions.start((min(start_x, x), min(start_y, y), max(start_x, x), max(start_y, y)))
