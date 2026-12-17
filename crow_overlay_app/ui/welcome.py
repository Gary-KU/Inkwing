"""First run precedes hotkeys, networking and localized imports. Tk owns the whole page."""

import math
import time
import tkinter as tk
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from tkinter import messagebox

from PIL import Image, ImageTk

from crow_overlay_app.config import language, settings
from crow_overlay_app.paths import ICON
from crow_overlay_app.platform import startup, win32
from crow_overlay_app.ui import welcome_art as art
from crow_overlay_app.ui.controls import Button, Segmented, surface
from crow_overlay_app.ui.forms import InsetForm
from crow_overlay_app.ui.theme import (
    UI_FAMILY,
    blend,
    dpi_scale,
    theme_name,
    tk_font,
    tokens,
)
from crow_overlay_app.updates import jobs

_EVENT = r"Local\InkwingWelcome"
_SKIP = {"--verify", "--test", "--offline", "--capture", "--startup"}


@dataclass(frozen=True)
class Choices:
    locale: str
    daily: bool
    logon: bool

    @classmethod
    def load(cls):
        return cls(
            language.preference(), settings.read_flag(settings.AUTO_UPDATES), startup.enabled()
        )

    def save(self, original: "Choices", first: bool) -> None:
        if self.locale not in language.CHOICES:
            raise ValueError(self.locale)

        def apply_startup():
            if original.logon != self.logon:
                startup.set_enabled(self.logon)

        # Even accepting the system language is a recorded first-run choice.
        settings.save_welcome(
            language.PREFERENCE,
            self.locale if first or self.locale != original.locale else None,
            self.daily if self.daily != original.daily else None,
            apply_startup,
        )


def before_launch(args: Sequence[str], *, reader=False) -> bool:
    """Share one initial welcome across both launchers. Never prompt in automation."""
    if _SKIP.intersection(args):
        return True
    if "--welcome" not in args and settings.has_preferences():
        return True
    win32.enable_dpi_awareness()
    handle, existing = win32.create_event(_EVENT)
    try:
        if existing and handle:
            win32.signal(handle)
            return False
        root = tk.Tk(className="InkwingWelcome")
        root.withdraw()
        page = Welcome(root, initial=True, reader=reader or "--code" in args)

        def check_repeat():
            if win32.signalled(handle):
                page.show()
            page.repeat = root.after(350, check_repeat)

        if handle:
            check_repeat()
        page.show()
        root.mainloop()
        return page.accepted
    finally:
        if handle:
            win32.close_handle(handle)


def open_settings(root: tk.Tk, changed: Callable[[bool], None]) -> None:
    """Reopen with a private preview, leaving the running app's language unchanged."""
    page = getattr(root, "welcome", None)
    if page is None:
        win = tk.Toplevel(root, class_="InkwingWelcome")
        win.withdraw()
        root.welcome = page = Welcome(win, changed=changed, reader=root.updates.reader)
    page.show()


class Welcome(InsetForm):
    def __init__(self, win, *, initial=False, reader=False, changed=None):
        self.win = win
        self.initial, self.reader, self.changed = initial, reader, changed
        self.online = jobs.online()
        self.original = self.choice = Choices.load()
        self.system = language.system_language()
        self.accepted = False
        self.animation = None
        self.repeat = None
        self.started = False
        base = tokens(theme_name())
        self.theme = t = replace(
            base, bg=blend(base.bg, base.paper, 0.12 if base.dark else 0.39)
        )
        self.scale = dpi_scale(win)
        left, top, right, bottom = win32.work_area(*win.winfo_pointerxy())
        available = (bottom - top) / self.scale
        self.compact = available < 669
        self.hero_height = (
            max(50, min(art.HEIGHT, round(available - 428))) if self.compact else art.HEIGHT
        )
        self.width = min(art.WIDTH, round((right - left) / self.scale) - 18)
        self.margin = 38 if self.width >= 550 else 18
        win.title("Inkwing")
        win.configure(bg=t.bg)
        win.resizable(False, False)
        if ICON.is_file():
            win.iconbitmap(str(ICON))
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", self.close)
        win.bind("<Return>", self._default)
        self._header()
        self._form()
        self._footer()
        self._localize()
        win32.titlebar(win, t.dark, t.bg)
        win.update_idletasks()
        x = left + max(0, (right - left - win.winfo_reqwidth()) // 2)
        y = top + max(0, (bottom - top - win.winfo_reqheight() - self.px(34)) // 2)
        win.geometry(f"+{x}+{y}")

    def text(self, key: str) -> str:
        return language.localized(self.english, key)

    @property
    def english(self) -> bool:
        locale = self.system if self.choice.locale == "system" else self.choice.locale
        return locale == "en"

    def _header(self):
        t = self.theme
        size = (self.px(self.width), self.px(self.hero_height))
        self.canvas = canvas = tk.Canvas(
            self.win, bg=t.bg, bd=0, highlightthickness=0, width=size[0], height=size[1]
        )
        canvas.pack()
        image = art.currents(t, self.scale)
        if image.size != size:
            image = image.resize(size, Image.Resampling.LANCZOS)
        self.backdrop = ImageTk.PhotoImage(image, master=canvas)
        canvas.create_image(0, 0, image=self.backdrop, anchor="nw")
        self.badge = art.mark(self.scale)
        self.mark = canvas.create_image(size[0] // 2, size[1] // 2)
        self._pose(1)
        title_area = tk.Frame(self.win, bg=t.bg, height=self.px(45))
        title_area.pack(fill="x")
        self.heading = self.label(title_area, "", 32, t.ink)
        self.heading.place(relx=0.5, rely=0.5, anchor="center")
        hint = tk.Frame(self.win, bg=t.bg)
        hint.pack(pady=(self.px(7), self.px(12 if self.compact else 24)))
        if not self.reader:
            for key in ("Alt", "X"):
                well = surface(hint, blend(t.bg, t.ink, 0.065), 6, side="left", padx=self.px(1))
                cap = self.label(well, key, t.type.small, t.ink)
                cap.configure(font=tk_font(13, True, scale=self.scale, family="Segoe UI"))
                cap.pack(padx=self.px(4))
        self.subtitle = self.label(hint, "", t.type.input, t.mute)
        self.subtitle.pack(side="left", padx=(self.px(8) if not self.reader else 0, 0))

    def _form(self):
        t = self.theme
        card = surface(
            self.win, t.paper, 20, specular=t.specular, fill="x", padx=self.px(self.margin)
        )
        self.labels = []
        self.captions = []
        self.switches = {}
        for index, key in enumerate(("language", "refresh", "startup")):
            if index:
                tk.Frame(card, height=1, bg=blend(t.paper, t.ink, 0.10)).pack(
                    fill="x", padx=(self.px(56), self.px(16))
                )
            height = (52 if self.compact else 63) if not index else (58 if self.compact else 72)
            row = tk.Frame(card, bg=t.paper, height=self.px(height))
            row.pack(fill="x")
            icon = tk.Label(row, bg=t.paper, bd=0, padx=0, pady=0)
            icon.photo = ImageTk.PhotoImage(art.tile(key, t, self.scale), master=row)
            icon.configure(image=icon.photo)
            icon.place(x=self.px(12), rely=0.5, anchor="w")
            title = self.label(row, "", t.type.input, t.ink)
            title.place(x=self.px(56), rely=0.5, y=self.px(-11 if index else 0), anchor="w")
            self.labels.append(title)
            if index == 0:
                self.lang = Segmented(
                    row,
                    language.CHOICES,
                    self.choice.locale,
                    self._language,
                    t,
                    width=min(268, self.width - 2 * self.margin - 192),
                    height=32,
                    literal=True,
                )
                self.lang.place(relx=1, x=-self.px(12), rely=0.5, anchor="e")
            else:
                caption = self.label(row, "", t.type.small, t.mute)
                caption.place(x=self.px(56), rely=0.5, y=self.px(11), anchor="w")
                self.captions.append(caption)
                field = "daily" if index == 1 else "logon"
                switch = self.button(row, "", lambda name=field: self._toggle(name))
                switch.configure(switch=getattr(self.choice, field))
                switch.place(relx=1, x=-self.px(10), rely=0.5, anchor="e")
                self.switches[field] = switch
                for widget in (row, title, icon, caption):
                    widget.configure(cursor="hand2")
                    widget.bind("<ButtonRelease-1>", lambda _, button=switch: button.invoke())

    def _footer(self):
        t = self.theme
        self.action = Button(
            self.win,
            "",
            self.accept,
            color=t.primary,
            ink=t.on_primary,
            hover=t.pressed,
            dim=t.disabled,
            bold=True,
            size=16,
            height=44,
            radius=22,
            min_width=210,
            theme=t,
        )
        self.action.pack(pady=(self.px(16 if self.compact else 26), self.px(10)))
        self.foot = self.label(self.win, "", t.type.small, t.mute)
        self.foot.pack(pady=(0, self.px(15 if self.compact else 25)))

    def _toggle(self, name):
        value = not getattr(self.choice, name)
        self.choice = replace(self.choice, **{name: value})
        self.switches[name].configure(switch=value)

    def _language(self, _label):
        self.choice = replace(self.choice, locale=language.CHOICES[self.lang.current()])
        self._localize()

    def _localize(self):
        text = self.text
        self.win.title("Inkwing" if self.initial else text("欢迎与设置"))
        self.heading.configure(
            text=text("欢迎使用墨翎"),
            font=tk_font(
                33 if self.english else 31,
                True,
                scale=self.scale,
                family="Segoe UI" if self.english else UI_FAMILY,
            ),
        )
        caption = "让注释留在代码旁边。" if self.reader else "框选屏幕上的文字，在原处看译文。"
        self.subtitle.configure(text=text(caption))
        options = (text("系统默认"), "简体中文", "English")
        self.lang.set_values(options, options[language.CHOICES.index(self.choice.locale)])
        family = "Segoe UI" if self.english else UI_FAMILY
        for label, key in zip(self.labels, ("界面语言", "自动检查更新", "开机自启动")):
            label.configure(
                text=text(key), font=tk_font(15, True, scale=self.scale, family=family)
            )
        info = (
            "每天检查新版本，由你决定是否下载。"
            if self.online
            else "当前翻译引擎会暂停自动检查，仍可手动检查。"
        )
        self.captions[0].configure(text=text(info))
        self.captions[1].configure(text=text("登录 Windows 后在后台运行，不弹出窗口。"))
        self.action.configure(text=text("开始使用" if self.initial else "保存设置"))
        if self.initial:
            tip = "稍后可在「更新与反馈」中更改。"
        elif self.original.locale != self.choice.locale:
            tip = "语言更改将在下次打开墨翎时生效。"
        else:
            tip = "这些设置仅对当前 Windows 用户生效。"
        self.foot.configure(text=text(tip))

    def _pose(self, progress: float):
        # A short damped spring. The backdrop and all text stay still.
        delta = math.exp(-6 * progress) * math.cos(7.6 * progress) if progress < 1 else 0
        size = round(min(134, self.hero_height * 0.86) * self.scale * (1 - 0.24 * delta))
        frame = self.badge.resize((size, size), Image.Resampling.LANCZOS)
        self.frame = ImageTk.PhotoImage(frame, master=self.canvas)
        self.canvas.itemconfigure(self.mark, image=self.frame)
        self.canvas.coords(
            self.mark, self.px(self.width / 2), self.px(self.hero_height / 2 + 10 * delta)
        )

    def _animate(self, start):
        elapsed = (time.monotonic() - start) / 0.55
        self._pose(min(1, elapsed))
        self.animation = self.win.after(16, self._animate, start) if elapsed < 1 else None

    def show(self):
        if self.initial and not self.started and win32.animations_enabled():
            self._animate(time.monotonic())
        self.started = True
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()
        win32.foreground(win32.get_hwnd(self.win))

    def _default(self, event):
        if event.widget not in self.switches.values() and event.widget is not self.action:
            self.accept()
        return "break"

    def accept(self):
        try:
            self.choice.save(self.original, self.initial)
        except OSError:
            messagebox.showwarning(
                "Inkwing",
                self.text("无法保存设置。请检查 Windows 权限或关闭开机自启动后重试。"),
                parent=self.win,
            )
            return
        self.accepted = True
        if self.changed and self.original.daily != self.choice.daily:
            self.changed(self.choice.daily)
        self.close()

    def close(self, event=None):
        if self.repeat:
            self.win.after_cancel(self.repeat)
            self.repeat = None
        if self.animation:
            self.win.after_cancel(self.animation)
            self.animation = None
        if not self.initial:
            self.win.master.welcome = None
        self.win.destroy()
