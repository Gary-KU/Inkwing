"""Screen selection widgets. Capture ownership and task state live in the controller."""

from __future__ import annotations

import tkinter as tk
from typing import TYPE_CHECKING

from crow_overlay_app.config.language import ui
from crow_overlay_app.platform import shortcut, win32
from crow_overlay_app.ui.core.theme import WHITE, dpi_scale, px, tk_font, tokens

if TYPE_CHECKING:
    from crow_overlay_app.code_reader.controller import CodeReaderController


class CodeSelection:
    """Watch a single drag and return its screen-space rectangle to the controller."""

    def __init__(self, controller: CodeReaderController, ticket: int, auto: bool) -> None:
        self.root = controller.root
        theme = tokens(controller.window.theme)
        scale = dpi_scale(self.root)
        self.win = win = tk.Toplevel(self.root)
        switch = shortcut.captures
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", 0.19 if auto else 0.35)
        x, y, width, height = win32.virtual_screen()
        canvas = tk.Canvas(win, bg=theme.selector, cursor="crosshair", highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        win.geometry(f"{width}x{height}+0+0")
        win.deiconify()
        win.update_idletasks()
        hwnd = win32.get_hwnd(win)
        win32.activate_picker(hwnd, x, y, width, height)
        win32.set_capture(hwnd)
        canvas.create_text(
            win32.primary_width() // 2 - x,
            px(47, scale) - y,
            fill=WHITE,
            text=(
                ui("松手发送给 {0}    ·    右键取消", ui(controller.provider()))
                if auto
                else ui("框选代码    ·    右键取消")
            ),
            font=tk_font(theme.type.title, True, scale=scale),
        )
        self.anchor = None

        def down(event: tk.Event) -> None:
            if controller.selection is not self:
                return
            canvas.grab_set()
            self.anchor = event.x_root, event.y_root

        def drag(event: tk.Event) -> None:
            if controller.selection is self and self.anchor:
                canvas.delete("box")
                start_x, start_y = self.anchor
                canvas.create_rectangle(
                    start_x - x,
                    start_y - y,
                    event.x,
                    event.y,
                    outline=theme.mark,
                    width=px(3, scale),
                    fill=WHITE,
                    tags="box",
                )

        def up(event: tk.Event) -> None:
            if controller.selection is not self or not self.anchor:
                return
            if self.picker_escape.cancelled() or ticket != switch.current():
                if ticket + 2 == switch.current():
                    controller.last_request = ticket + 2
                controller.end_selection(background=True)
                return
            start_x, start_y = self.anchor
            if abs(start_x - event.x_root) < 22 or abs(start_y - event.y_root) < 10:
                self.anchor = None
                canvas.delete("box")
                if canvas.grab_current() == canvas:
                    canvas.grab_release()
                return
            controller.end_selection(
                (
                    min(start_x, event.x_root),
                    min(start_y, event.y_root),
                    max(start_x, event.x_root),
                    max(start_y, event.y_root),
                )
            )

        canvas.bind("<Button-1>", down)
        canvas.bind("<B1-Motion>", drag)
        canvas.bind("<ButtonRelease-1>", up)
        win.bind("<Button-3>", lambda e: controller.end_selection())
        win.bind("<Escape>", lambda e: controller.end_selection())
        canvas.focus_force()
        self.picker_escape = shortcut.SelectionEscape(
            lambda: controller.events.put(("cancel_picker", self))
        )

        def guard() -> None:
            if controller.selection is not self:
                return
            if self.picker_escape.cancelled() or not (switch.current() & 1):
                controller.end_selection(background=True)
                return
            if shortcut.picker_obscured(hwnd):
                win32.raise_window(hwnd)
            win.after(30, guard)

        win.after(16, guard)

    def close(self) -> None:
        """Release the native Escape listener and any live Tk mouse grab."""
        win = self.win
        self.anchor = None
        grabbed = win.grab_current()
        if grabbed and grabbed.winfo_toplevel() == win:
            grabbed.grab_release()
        if self.picker_escape:
            self.picker_escape.close()
            self.picker_escape = None
        win32.clear_picker(win32.get_hwnd(win))
        win.destroy()
