"""Screen selection widgets. Capture ownership and task state live in the controller."""

import tkinter as tk
from crow_overlay_app.platform import win32, shortcut
from crow_overlay_app.ui.theme import WHITE,dpi_scale,px,tk_font,tokens


class CodeSelection:
    """Watch a single drag and return its screen-space rectangle to the controller."""

    def __init__(self, controller, ticket: int, auto: bool):
        self.root = controller.root
        theme=tokens(controller.window.theme)
        scale=dpi_scale(self.root)
        self.win = win = tk.Toplevel(self.root)
        switch = shortcut.captures
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", 0.19 if auto else 0.35)
        x, y, w, h = win32.virtual_screen()
        pad = tk.Canvas(win, bg=theme.selector, cursor="crosshair", highlightthickness=0)
        pad.pack(fill="both", expand=True)
        win.geometry(f"{w}x{h}+0+0")
        win.deiconify()
        win.update_idletasks()
        hwnd = win32.get_hwnd(win)
        win32.activate_picker(hwnd, x, y, w, h)
        win32.set_capture(hwnd)
        pad.create_text(
            win32.primary_width() // 2 - x,
            px(47,scale) - y,
            fill=WHITE,
            text=(
                f"松手发送给 {controller.provider()}    ·    右键取消"
                if auto
                else "框选代码    ·    右键取消"
            ),
            font=tk_font(theme.type.title,True,scale=scale),
        )
        self.anchor = None

        def down(e):
            if controller.selection is not self:
                return
            pad.grab_set()
            self.anchor = e.x_root, e.y_root

        def drag(e):
            if controller.selection is self and self.anchor:
                pad.delete("box")
                a, b = self.anchor
                pad.create_rectangle(
                    a - x, b - y, e.x, e.y, outline=theme.mark, width=px(3,scale), fill=WHITE, tags="box"
                )

        def up(e):
            if controller.selection is not self or not self.anchor:
                return
            if self.picker_escape.cancelled() or ticket != switch.current():
                if ticket + 2 == switch.current():
                    controller.last_request = ticket + 2
                controller.end_selection(background=True)
                return
            a, b = self.anchor
            if abs(a - e.x_root) < 22 or abs(b - e.y_root) < 10:
                self.anchor = None
                pad.delete("box")
                if pad.grab_current() == pad:
                    pad.grab_release()
                return
            controller.end_selection(
                (min(a, e.x_root), min(b, e.y_root), max(a, e.x_root), max(b, e.y_root))
            )

        pad.bind("<Button-1>", down)
        pad.bind("<B1-Motion>", drag)
        pad.bind("<ButtonRelease-1>", up)
        win.bind("<Button-3>", lambda e: controller.end_selection())
        win.bind("<Escape>", lambda e: controller.end_selection())
        pad.focus_force()
        self.picker_escape = shortcut.SelectionEscape(
            lambda: controller.events.put(("cancel_picker", self))
        )

        def guard():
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
        win.destroy()
