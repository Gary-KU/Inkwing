"""A small non-activating companion to the click-through line annotations."""
from crow_overlay_app.platform import win32
import tkinter as tk

from crow_overlay_app.ui.controls import Button


def position(area, width, height):
    x, y, right, bottom = area
    work = win32.monitor_work_area(area)
    if work is None:
        return x, bottom + 8
    l, t, r, b = work
    left = max(l + 8, min(x, r - width - 8))
    if bottom + height + 16 <= b:
        return left, bottom + 8
    if y - height - 16 >= t:
        return left, y - height - 8
    top = max(t + 8, min(y, b - height - 8))
    if right + width + 16 <= r:
        return right + 8, top
    if x - width - 16 >= l:
        return x - width - 8, top
    return r - width - 8, b - height - 8


class Companion:
    def __init__(self, reader):
        self.reader = reader
        self.win = None
        self.last = None

    def hide(self):
        if self.win:
            self.win.destroy()
        self.win = self.last = None

    def _create(self):
        r = self.reader
        win = self.win = tk.Toplevel(r.root, bg=r.bg)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", .97)
        row = tk.Frame(win, bg=r.bg)
        row.pack(fill="x", padx=7, pady=5)
        if hasattr(r, "mark"):
            tk.Label(row, image=r.mark, bg=r.bg, bd=0).pack(side="left", padx=(2, 6))
        self.title = r.label(row, "", r.ink, 14, True)
        self.title.pack(side="left", padx=(2, 11))
        for caption, action in (("×", r.dismiss_hud), ("展开", r.show)):
            b = Button(row, caption, action, color=r.bg if caption == "×" else r.paper,
                       ink=r.mute if caption == "×" else r.accent, dim=r.mute, hover=r.hover,
                       height=30, size=20 if caption == "×" else 13, pad=8, radius=9)
            b.pack(side="right", padx=(1, 0))
        self.detail = r.label(win, "", r.ink, 14)
        self.detail.configure(wraplength=364, justify="left", anchor="w", padx=13, pady=10, bg=r.paper)
        for widget in (self.title, self.detail):
            widget.configure(cursor="hand2")
            widget.bind("<ButtonRelease-1>", lambda e: r.show())
        win.bind("<Button-3>", lambda e: r.dismiss_hud())
        win.protocol("WM_DELETE_WINDOW", r.dismiss_hud)
        win.update_idletasks()
        self.handle = win32.get_hwnd(win)
        win32.make_tool_window(self.handle)
        win32.set_capture(self.handle)

    def display(self, area, title, detail=""):
        if self.last == (area, title, detail):
            return
        if not self.win:
            self._create()
        self.title.configure(text=title)
        if detail:
            self.detail.configure(text=detail)
            self.detail.pack(fill="x", padx=7, pady=(0, 7))
        else:
            self.detail.pack_forget()
        win = self.win
        win.update_idletasks()
        width = max(252, win.winfo_reqwidth())
        height = win.winfo_reqheight()
        x, y = position(area, width, height)
        win.geometry(f"{width}x{height}+{max(0,x)}+{max(0,y)}")
        win.update_idletasks()
        win.deiconify()
        hwnd = self.handle
        win32.round_region(hwnd, width, height, 26)
        if not win32.place(hwnd, x, y, width, height):
            raise OSError("Unable to place the annotation companion")
        win32.set_capture(hwnd)
        self.last = area, title, detail
