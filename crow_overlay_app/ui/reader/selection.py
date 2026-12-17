"""Keep selection input separate from click-through artwork on the reader's Tk thread."""

from __future__ import annotations

import tkinter as tk
from typing import TYPE_CHECKING

from PIL import ImageTk

from crow_overlay_app.platform import shortcut, win32
from crow_overlay_app.ui.core.picker_art import code_hint, corner_grip
from crow_overlay_app.ui.core.theme import TRANSPARENT_KEY, dpi_scale, px, tokens

if TYPE_CHECKING:
    from crow_overlay_app.code_reader.controller import CodeReaderController


class CodeSelection:
    """Own one drag. The controller owns capture tickets and starts OCR after close."""

    def __init__(self, controller: CodeReaderController, ticket: int, auto: bool) -> None:
        self.controller, self.ticket = controller, ticket
        self.anchor: tuple[int, int] | None = None
        self.closed = False
        self.scale = scale = dpi_scale(controller.root)
        palette = tokens(controller.window.theme)
        left, top, right, _ = win32.work_area(*controller.root.winfo_pointerxy())
        provider = controller.provider() if auto else None
        caption = code_hint(palette, scale, provider, right - left - px(24, scale))
        x, y, width, height = self.desktop = win32.virtual_screen()
        self.area = (x, y, x + width, y + height)

        # A nonzero alpha keeps even the clear crop mouse-active. Only the dimmer
        # gets a native hole, so the drag never reaches the application underneath.
        self.win = win = self._window(controller.root, palette.selector)
        win.attributes("-alpha", 0.01)
        win.configure(cursor="crosshair")
        self.shade = self._window(win, palette.selector)
        self.shade.attributes("-alpha", 0.28)
        self.art = self._window(win, TRANSPARENT_KEY)
        self.art.attributes("-transparentcolor", TRANSPARENT_KEY)
        self.canvas = canvas = tk.Canvas(
            self.art, bg=TRANSPARENT_KEY, highlightthickness=0, bd=0
        )
        canvas.pack(fill="both", expand=True)
        self.caption = ImageTk.PhotoImage(caption, master=canvas)
        self.grip = ImageTk.PhotoImage(corner_grip(palette, scale), master=canvas)
        cx = left + (right - left - caption.width) // 2
        cy = top + px(34, scale)
        self.hint_bounds = (cx, cy, cx + caption.width, cy + caption.height)
        canvas.create_image(cx - x, cy - y, image=self.caption, anchor="nw", tags="hint")
        self.strokes = [
            canvas.create_rectangle(
                0, 0, 0, 0, outline=color, width=px(size, scale), tags="box", state="hidden"
            )
            for color, size in ((palette.paper, 4), (palette.mark, 2))
        ]
        self.corners = [
            canvas.create_image(0, 0, image=self.grip, tags="box", state="hidden")
            for _ in range(4)
        ]
        win.bind("<ButtonPress-1>", self.down)
        win.bind("<B1-Motion>", self.drag)
        win.bind("<ButtonRelease-1>", self.up)
        win.bind("<Button-3>", self.cancel)
        win.bind("<Escape>", self.cancel)
        win.protocol("WM_DELETE_WINDOW", self.cancel)

        for layer in (win, self.shade, self.art):
            layer.deiconify()
            layer.update_idletasks()
            hwnd = win32.get_hwnd(layer)
            win32.set_capture(hwnd, include=True)
            if layer is not win:
                win32.click_through(hwnd)
                win32.place(hwnd, *self.desktop)
        self.hwnd = win32.get_hwnd(win)
        win32.activate_picker(self.hwnd, *self.desktop)
        self._raise_layers()
        win.focus_force()
        self.picker_escape = shortcut.SelectionEscape(
            lambda: controller.events.put(("cancel_picker", self))
        )
        win.after(16, self.guard)

    def _window(self, parent: tk.Misc, background: str) -> tk.Toplevel:
        layer = tk.Toplevel(parent, bg=background)
        layer.withdraw()
        layer.overrideredirect(True)
        layer.attributes("-topmost", True)
        x, y, width, height = self.desktop
        layer.geometry(f"{width}x{height}+{x}+{y}")
        return layer

    def _raise_layers(self) -> None:
        for layer in (self.win, self.shade, self.art):
            win32.raise_window(win32.get_hwnd(layer))

    def guard(self) -> None:
        """Keep focus on the input window until the user cancels or Translate takes over."""
        if self.closed or self.controller.selection is not self:
            return
        if self.picker_escape.cancelled() or not (shortcut.captures.current() & 1):
            self.controller.end_selection(background=True)
            return
        if shortcut.picker_obscured(self.hwnd, win32.get_hwnd(self.art)):
            self._raise_layers()
        self.win.after(30, self.guard)

    def cancel(self, event: tk.Event | None = None) -> str:
        if not self.closed and self.controller.selection is self:
            self.controller.end_selection()
        return "break"

    def down(self, event: tk.Event) -> None:
        if not self.closed and self.controller.selection is self:
            self.win.grab_set()
            self.anchor = event.x_root, event.y_root

    def _bounds(self, event: tk.Event) -> win32.Rect:
        assert self.anchor is not None
        start_x, start_y = self.anchor
        x, y = event.x_root, event.y_root
        return min(x, start_x), min(y, start_y), max(x, start_x), max(y, start_y)

    def drag(self, event: tk.Event) -> None:
        """Move existing canvas items in physical coordinates, including negative origins."""
        if self.closed or self.controller.selection is not self or self.anchor is None:
            return
        x, y, right, bottom = box = self._bounds(event)
        win32.cutout(win32.get_hwnd(self.shade), self.area, box)
        left, top, end, base = self.hint_bounds
        overlap = x < end and right > left and y < base and bottom > top
        self.canvas.itemconfigure("hint", state="hidden" if overlap else "normal")
        dx, dy = self.area[:2]
        pad = px(2, self.scale)
        x, y = x - dx - pad, y - dy - pad
        right, bottom = right - dx + pad, bottom - dy + pad
        for stroke in self.strokes:
            self.canvas.coords(stroke, x, y, right, bottom)
        for grip, point in zip(self.corners, ((x, y), (right, y), (x, bottom), (right, bottom))):
            self.canvas.coords(grip, *point)
        self.canvas.itemconfigure("box", state="normal")

    def up(self, event: tk.Event) -> None:
        if self.closed or self.controller.selection is not self or self.anchor is None:
            return
        current = shortcut.captures.current()
        if self.picker_escape.cancelled() or self.ticket != current:
            if self.ticket + 2 == current:
                self.controller.last_request = current
            self.controller.end_selection(background=True)
            return
        x, y, right, bottom = box = self._bounds(event)
        if right - x < 22 or bottom - y < 10:
            self.anchor = None
            self.canvas.itemconfigure("box", state="hidden")
            self.canvas.itemconfigure("hint", state="normal")
            win32.cutout(win32.get_hwnd(self.shade), self.area, None)
            if self.win.grab_current() == self.win:
                self.win.grab_release()
            return
        self.controller.end_selection(box)

    def close(self) -> None:
        """Remove the picker and both visible children before the controller reads pixels."""
        if self.closed:
            return
        self.closed = True
        self.anchor = None
        if self.win.grab_current() == self.win:
            self.win.grab_release()
        win32.clear_picker(self.hwnd)
        self.win.destroy()
        self.picker_escape.close()
        win32.flush()
