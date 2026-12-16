"""Keyboard and pointer navigation for Crow's screen-edge-aware popovers."""
import ctypes as ct
from ctypes import wintypes as wt
import tkinter as tk
from PIL import ImageTk
from crow_overlay_app.ui.menu_art import render

_user = ct.windll.user32
_user.MonitorFromPoint.argtypes = (wt.POINT, wt.DWORD)
_user.MonitorFromPoint.restype = wt.HANDLE
_user.GetParent.restype = wt.HWND


class _Monitor(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("screen", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]


def work_area(x, y):
    info = _Monitor()
    info.size = ct.sizeof(info)
    monitor = wt.HANDLE(_user.MonitorFromPoint(wt.POINT(x,y), 2))
    if _user.GetMonitorInfoW(monitor, ct.byref(info)):
        r = info.work
        return r.left, r.top, r.right, r.bottom
    return 0, 0, _user.GetSystemMetrics(0), _user.GetSystemMetrics(1)


class Menu:
    def __init__(self, root):
        self.root = root
        self.win = None
        self.stack = []

    def visible(self):
        return self.win is not None

    def close(self):
        if self.win is not None:
            win, self.win = self.win, None
            if win.grab_current() == win:
                win.grab_release()
            win.destroy()
        self.stack.clear()
        self.frames = {}

    def open(self, rows, theme, x, y):
        self.close()
        self.theme = theme
        self.area = work_area(x,y)
        self.anchor = x,y
        self.scale = min(1.25, max(.90, self.root.winfo_fpixels("1i") / 96))
        win = self.win = tk.Toplevel(self.root, bg="#ff00fe")
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-transparentcolor", "#ff00fe")
        self.view = tk.Label(win, bg="#ff00fe", bd=0, highlightthickness=0)
        self.view.pack()
        win.bind("<Motion>", self.motion)
        win.bind("<Button-1>", self.click)
        win.bind("<Button-3>", lambda e: self.back())
        win.bind("<Escape>", lambda e: self.back())
        for key in ("Up", "Down", "Left", "Right", "Return", "space", "BackSpace"):
            win.bind("<"+key+">", self.key)
        win.bind("<FocusOut>", lambda e: self.root.after_idle(self.check_focus, win))
        self.page(rows)
        win.grab_set()
        win.focus_force()
        return "break"

    def check_focus(self, win):
        if self.win is win and win.focus_displayof() != win:
            self.close()

    def page(self, rows, title="", hover=-1):
        self.rows, self.title = rows, title
        self.frames = {}
        l,t,r,b = self.area
        self.hover = None
        self.highlight(hover)
        w,h = self.view.photo.width(), self.view.photo.height()
        factor = min((r-l-16)/w,(b-t-16)/h)
        if factor < 1:
            self.scale *= factor
            self.frames.clear()
            self.hover = None
            self.highlight(hover)
            w,h = self.view.photo.width(), self.view.photo.height()
        x,y = self.anchor
        if y+h+8 > b and y-h-8 >= t:
            y -= h+8
        x,y = max(l+8,min(x,r-w-8)),max(t+8,min(y,b-h-8))
        win = self.win
        win.geometry(f"{w}x{h}+{x}+{y}")
        win.update_idletasks()
        win.deiconify()
        win.update_idletasks()
        hwnd = wt.HWND(_user.GetParent(win.winfo_id()))
        _user.SetWindowPos(hwnd, wt.HWND(-1), x,y,w,h,0x50)
        _user.SetWindowDisplayAffinity(hwnd,0x11)

    def highlight(self, index):
        if self.hover == index:
            return
        if index not in self.frames:
            image, self.hits = render(self.rows,self.theme,index,self.title,self.scale)
            self.frames[index] = ImageTk.PhotoImage(image,master=self.win)
        self.hover = index
        self.view.photo = self.frames[index]
        self.view.configure(image=self.view.photo, cursor="hand2" if index >= 0 else "arrow")

    def hit(self, e):
        x,y = e.x_root-self.view.winfo_rootx(), e.y_root-self.view.winfo_rooty()
        for i, box in enumerate(self.hits):
            if box and box[0]<=x<box[2] and box[1]<=y<box[3] and not self.rows[i].get("disabled"):
                return i
        return -1

    def motion(self,e):
        self.highlight(self.hit(e))

    def click(self,e):
        if not (self.view.winfo_rootx() <= e.x_root < self.view.winfo_rootx()+self.view.winfo_width()
                and self.view.winfo_rooty() <= e.y_root < self.view.winfo_rooty()+self.view.winfo_height()):
            self.close()
        else:
            self.invoke(self.hit(e))
        return "break"

    def invoke(self,i):
        if i < 0 or self.rows[i].get("disabled"):
            return
        row = self.rows[i]
        if row.get("kind") == "back":
            self.back()
        elif "children" in row:
            self.stack.append((self.rows,self.title,i))
            title = row["label"]
            self.page([dict(kind="back",label=title),dict(kind="separator"),*row["children"]()], title)
        elif "command" in row:
            self.close()
            row["command"]()

    def back(self):
        if self.stack:
            self.page(*self.stack.pop())
        else:
            self.close()
        return "break"

    def key(self,e):
        if e.keysym in ("Left","BackSpace"):
            return self.back()
        if e.keysym in ("Return","space"):
            self.invoke(self.hover)
        elif e.keysym == "Right":
            if self.hover >= 0 and "children" in self.rows[self.hover]:
                self.invoke(self.hover)
        else:
            choices = [i for i,box in enumerate(self.hits) if box and not self.rows[i].get("disabled")]
            if choices:
                step = 1 if e.keysym=="Down" else -1
                pos = choices.index(self.hover) if self.hover in choices else (-1 if step==1 else 0)
                self.highlight(choices[(pos+step)%len(choices)])
        return "break"
