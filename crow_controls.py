"""Small, keyboard-accessible controls for the Windows code reader."""
import ctypes as ct
import tkinter as tk
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont, ImageTk


def titlebar(window, dark, color):
    window.update_idletasks()
    user = ct.windll.user32
    user.GetParent.restype = ct.c_void_p
    handle = ct.c_void_p(user.GetParent(window.winfo_id()))
    rgb = int.from_bytes(bytes.fromhex(color[1:]), "little")
    for prop, val in ((20, int(dark)), (33, 2), (35, rgb)):
        data = ct.c_int(val)
        ct.windll.dwmapi.DwmSetWindowAttribute(handle, prop, ct.byref(data), 4)


@lru_cache(maxsize=14)
def face(size, bold=False):
    return ImageFont.truetype("msyhbd.ttc" if bold else "msyh.ttc", size*3)


def symbol(draw, kind, x, y, color):
    def line(*xy):
        points = [(x+i*3, y+j*3) for i, j in zip(xy[::2], xy[1::2])]
        draw.line(points, fill=color, width=5, joint="curve")
        for p, q in (points[0], points[-1]):
            draw.ellipse((p-2, q-2, p+2, q+2), fill=color)
    def box(a, b, w, h, r=2):
        draw.rounded_rectangle((x+a*3, y+b*3, x+(a+w)*3, y+(b+h)*3),
                               r*3, outline=color, width=5)
    if kind == "crop":
        for a, b, dx, dy in ((2, 2, 4, 4), (16, 2, -4, 4),
                             (2, 16, 4, -4), (16, 16, -4, -4)):
            line(a+dx, b, a, b, a, b+dy)
        line(6, 9, 12, 9)
        line(9, 6, 9, 12)
    elif kind == "paste":
        box(2, 3, 14, 14)
        box(6, 1, 6, 4, 1)
        line(6, 9, 12, 9)
        line(6, 12, 10, 12)
    elif kind == "copy":
        box(6, 6, 11, 11)
        line(3, 11, 2, 11, 2, 3, 3, 2, 11, 2, 11, 3)
    elif kind == "tune":
        for b, a in ((5, 6), (13, 12)):
            line(1, b, a-3, b)
            line(a+3, b, 17, b)
            box(a-2.5, b-2.5, 5, 5, 3)
    elif kind == "clear":
        line(2, 4, 16, 4)
        line(7, 1, 11, 1)
        line(4, 4, 5, 16, 13, 16, 14, 4)
        line(8, 8, 8, 12)
        line(10.5, 8, 10.5, 12)
    elif kind == "back":
        line(7, 4, 2, 9, 7, 14)
        line(2, 9, 16, 9)
    elif kind == "appearance":
        box(1, 2, 16, 14, 4)
        line(7, 3, 7, 15)
        line(10, 8, 12, 10, 14, 8)
    elif kind == "spark":
        for a, b, r in ((7.5, 10, 7), (15, 3, 3)):
            points = ((0,-1),(.3,-.3),(1,0),(.3,.3),(0,1),(-.3,.3),(-1,0),(-.3,-.3))
            draw.polygon([(x+(a+i*r)*3, y+(b+j*r)*3) for i,j in points], fill=color)


def surface(master, color, radius=16, border=None, **pack):
    """Leave rounded corners visible around the child frame."""
    outer = tk.Frame(master, bg=master["bg"])
    outer.pack(**pack)
    inside = tk.Frame(outer, bg=color)
    inset = int(radius*.35)+1
    inside.pack(fill="both", expand=True, padx=inset, pady=inset)
    for x in (0, 1):
        for y in (0, 1):
            corner = Image.new("RGB", (radius*6, radius*6), master["bg"])
            ImageDraw.Draw(corner).rounded_rectangle((0,0,radius*6-1,radius*6-1), radius*3,
                                                    fill=color, outline=border, width=3)
            piece = corner.crop((x*radius*3, y*radius*3, (x+1)*radius*3, (y+1)*radius*3))
            photo = ImageTk.PhotoImage(piece.resize((radius,radius), Image.Resampling.LANCZOS))
            label = tk.Label(outer, image=photo, bd=0, highlightthickness=0)
            label.photo = photo
            label.place(relx=x, rely=y, anchor=("s" if y else "n")+("e" if x else "w"))
    for horizontal in (True, False):
        for edge in (0,1):
            strip = tk.Frame(outer, bg=color)
            if horizontal:
                strip.place(x=radius, rely=edge, relwidth=1, width=-2*radius,
                            height=inset, anchor="sw" if edge else "nw")
                if border:
                    tk.Frame(strip, bg=border, height=1).pack(side="bottom" if edge else "top", fill="x")
            else:
                strip.place(relx=edge, y=radius, relheight=1, height=-2*radius,
                            width=inset, anchor="ne" if edge else "nw")
                if border:
                    tk.Frame(strip, bg=border, width=1).pack(side="right" if edge else "left", fill="y")
    inside.lift()
    return inside


class Button(tk.Label):
    def __init__(self, master, text, command, *, color, ink, hover, dim, icon=None,
                 height=36, pad=14, size=14, bold=False, radius=11, min_width=0):
        super().__init__(master, bd=0, highlightthickness=0, bg=master["bg"], takefocus=1,
                         cursor="hand2", padx=0, pady=0)
        self.command, self.title = command, text
        self.color, self.ink, self.hover, self.dim = color, ink, hover, dim
        self.icon, self.height, self.pad, self.radius = icon, height, pad, radius
        self.face, self.min_width = face(size, bold), min_width
        self.over = self.down = self.focused = self.disabled = False
        self.switch = None
        for sequence, key, val in (("<Enter>", "over", True), ("<Leave>", "over", False),
                                   ("<ButtonPress-1>", "down", True),
                                   ("<FocusIn>", "focused", True), ("<FocusOut>", "focused", False)):
            self.bind(sequence, lambda _, k=key, v=val: self.change(k, v))
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<Return>", self.invoke)
        self.bind("<space>", self.invoke)
        self.paint()

    def change(self, key, value):
        setattr(self, key, value)
        self.paint()

    def release(self, event):
        pressed = self.down
        self.change("down", False)
        if pressed and 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def invoke(self, event=None):
        if not self.disabled:
            self.command()
        return "break"

    def configure(self, **kwargs):
        for name, key in (("text","title"), ("fg","ink"), ("bg","color"), ("icon","icon"),
                          ("hover","hover"), ("switch","switch")):
            if name in kwargs:
                setattr(self, key, kwargs.pop(name))
        if "state" in kwargs:
            self.disabled = kwargs.pop("state") == "disabled"
            kwargs.update(cursor="arrow" if self.disabled else "hand2", takefocus=not self.disabled)
        if kwargs:
            super().configure(**kwargs)
        self.paint()

    def paint(self):
        fg = self.dim if self.disabled else self.ink
        color = self.hover if self.over and not self.disabled else self.color
        width = self.face.getlength(self.title) + self.pad*6
        width += 76 if self.icon else 0
        width += 136 if self.switch is not None else 0
        w, h = max(round(width/3), self.min_width)*3, self.height*3
        bg = self.master["bg"]
        image = Image.new("RGB", (w,h), bg)
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((1,1,w-2,h-2), radius=self.radius*3, fill=color,
                               outline=self.ink if self.focused else None, width=4)
        x = (w-width)/2 + self.pad*3
        mid = h//2+(3 if self.down else 0)
        if self.icon:
            symbol(draw, self.icon, x, mid-27, fg)
            x += 76
        draw.text((x, mid-3), self.title, fill=fg, font=self.face, anchor="lm")
        if self.switch is not None:
            x = w-self.pad*3-106
            draw.rounded_rectangle((x, mid-32, x+106, mid+32), 32,
                                   fill="#29ba78" if self.switch else "#818898")
            x += 50 if self.switch else 7
            draw.ellipse((x,mid-25,x+49,mid+24), fill="white")
        self.photo = ImageTk.PhotoImage(image.resize((w//3,h//3), Image.Resampling.LANCZOS))
        super().configure(image=self.photo)


class Opacity(tk.Canvas):
    def __init__(self, master, value, update, fg, track):
        super().__init__(master, bg=master["bg"], width=94, height=28,
                         bd=0, highlightthickness=0, takefocus=1, cursor="hand2")
        self.value, self.update_alpha, self.fg, self.track = value, update, fg, track
        self.bind("<Button-1>", self.drag)
        self.bind("<B1-Motion>", self.drag)
        self.bind("<Left>", lambda e: self.set(self.value.get()-1))
        self.bind("<Right>", lambda e: self.set(self.value.get()+1))
        self.set(value.get())

    def drag(self, e):
        self.set(round(55+45*(e.x-9)/76))

    def set(self, v):
        v = min(100, max(55, v))
        self.value.set(v)
        self.update_alpha(v)
        x = round(9+76*(v-55)/45)
        self.delete("all")
        for end, color in ((85, self.track), (x, self.fg)):
            self.create_line(9,14,end,14,width=4,fill=color,capstyle="round")
        self.create_oval(x-7,7,x+7,21,fill="white",outline=self.fg,width=2)
