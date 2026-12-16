"""A small non-activating companion to the click-through line annotations."""
import ctypes as ct
from ctypes import wintypes as wt
import tkinter as tk

from crow_overlay_app.ui.controls import Button

user = ct.windll.user32
gdi = ct.windll.gdi32
user.MonitorFromRect.restype = user.GetParent.restype = wt.HANDLE
gdi.CreateRoundRectRgn.restype = wt.HANDLE


class _Monitor(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("screen", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]


def position(area, width, height):
    x, y, right, bottom = area
    info = _Monitor()
    info.size = ct.sizeof(info)
    monitor = wt.HANDLE(user.MonitorFromRect(ct.byref(wt.RECT(*area)), 2))
    if not user.GetMonitorInfoW(monitor, ct.byref(info)):
        return x, bottom + 8
    w = info.work
    left = max(w.left + 8, min(x, w.right - width - 8))
    if bottom + height + 16 <= w.bottom:
        return left, bottom + 8
    if y - height - 16 >= w.top:
        return left, y - height - 8
    top = max(w.top + 8, min(y, w.bottom - height - 8))
    if right + width + 16 <= w.right:
        return right + 8, top
    if x - width - 16 >= w.left:
        return x - width - 8, top
    return w.right - width - 8, w.bottom - height - 8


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
        self.handle = wt.HWND(user.GetParent(win.winfo_id()))
        # Tool window, never take keyboard focus from the source editor.
        style = user.GetWindowLongW(self.handle, -20)
        user.SetWindowLongW(self.handle, -20, style | 0x08000080)
        user.SetWindowDisplayAffinity(self.handle, 0x11)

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
        shape = wt.HANDLE(gdi.CreateRoundRectRgn(0, 0, width + 1, height + 1, 26, 26))
        if shape and not user.SetWindowRgn(hwnd, shape, True):
            gdi.DeleteObject(shape)
        if not user.SetWindowPos(hwnd, wt.HWND(-1), x, y, width, height, 0x50):
            raise OSError("Unable to place the annotation companion")
        user.SetWindowDisplayAffinity(hwnd, 0x11)
        self.last = area, title, detail
