"""First run precedes hotkeys, networking and localized imports. Tk owns the whole page."""

import math
import tkinter as tk
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from tkinter import messagebox

from PIL import Image, ImageTk

from crow_overlay_app.config import greetings, language, settings
from crow_overlay_app.paths import ICON
from crow_overlay_app.platform import startup, win32
from crow_overlay_app.ui import welcome_art as art
from crow_overlay_app.ui.companion_picker import CompanionPicker
from crow_overlay_app.ui.controls import Button, retint, surface
from crow_overlay_app.ui.drawing import AA
from crow_overlay_app.ui.forms import InsetForm
from crow_overlay_app.ui.motion import Motion
from crow_overlay_app.ui.theme import (
    THEMES,
    blend,
    dpi_scale,
    font,
    theme_name,
    tk_font,
    tokens,
    ui_family,
)
from crow_overlay_app.ui.theme_picker import ThemePicker
from crow_overlay_app.updates import jobs

_EVENT = r"Local\InkwingWelcome"
_SKIP = {"--verify", "--test", "--offline", "--capture", "--startup"}
_STEPS = ("language", "appearance", "companion", "refresh", "startup")
_OPTIONS_START = _STEPS.index("refresh")


def _palette(name):
    base = tokens(name)
    return replace(base, bg=blend(base.bg, base.paper, 0.12 if base.dark else 0.39))


@dataclass(frozen=True)
class Choices:
    locale: str
    daily: bool
    logon: bool
    appearance: str = THEMES[0]
    companion: str = settings.COMPANIONS[0]

    @classmethod
    def load(cls):
        return cls(
            language.preference(), settings.read_flag(settings.AUTO_UPDATES), startup.enabled(),
            theme_name(), settings.read_choice(settings.COMPANION, settings.COMPANIONS),
        )

    def save(self, original: "Choices", first: bool) -> None:
        if self.locale not in language.CHOICES:
            raise ValueError(self.locale)
        if self.appearance not in THEMES:
            raise ValueError(self.appearance)

        def apply_startup():
            if original.logon != self.logon:
                startup.set_enabled(self.logon)

        # Even accepting the system language is a recorded first-run choice.
        settings.save_welcome(
            language.PREFERENCE,
            self.locale if first or self.locale != original.locale else None,
            self.daily if self.daily != original.daily else None,
            apply_startup,
            appearance=self.appearance if self.appearance != original.appearance else None,
            companion=self.companion if self.companion != original.companion else None,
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
        self.region = greetings.local_greeting()
        self.accepted = False
        self.motion = Motion(win)
        self.progress = 0.0
        self.press = 0.0
        self.repeat = None
        self.started = False
        self.theme = t = _palette(self.choice.appearance)
        self.scale = dpi_scale(win)
        left, top, right, bottom = win32.work_area(*win.winfo_pointerxy())
        available = (bottom - top) / self.scale
        self.compact = available < 669
        self.hero_height = (
            max(50, min(art.HEIGHT, round(available - 428))) if self.compact else art.HEIGHT
        )
        self.width = min(art.WIDTH, round((right - left) / self.scale) - 18)
        self.margin = 52 if self.width >= 550 else 18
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
        self._go(0)
        win32.titlebar(win, t.dark, t.bg)
        win.update_idletasks()
        x = left + max(0, (right - left - win.winfo_reqwidth()) // 2)
        y = top + max(0, (bottom - top - win.winfo_reqheight() - self.px(34)) // 2)
        win.geometry(f"+{x}+{y}")

    @property
    def locale(self) -> str:
        return self.system if self.choice.locale == "system" else self.choice.locale

    def text(self, key: str) -> str:
        return language.localized(self.locale, key)

    def face(self, size, bold=False, locale=None):
        return tk_font(size, bold, scale=self.scale, family=ui_family(locale or self.locale))

    def _header(self):
        t = self.theme
        size = (self.px(self.width), self.px(self.hero_height))
        self.canvas = canvas = tk.Canvas(
            self.win, bg=t.bg, bd=0, highlightthickness=0, width=size[0], height=size[1]
        )
        canvas.pack()
        image = art.currents(self.scale)
        if image.size != size:
            image = image.resize(size, Image.Resampling.LANCZOS)
        self.backdrop = ImageTk.PhotoImage(image, master=canvas)
        canvas.create_image(0, 0, image=self.backdrop, anchor="nw")
        self.badge_side = self.px(min(134, self.hero_height * 0.86))
        # Prepare once. Keep expensive antialiasing and shadow work out of clicks.
        self.badges = [
            art.mark(self.scale, name).resize(
                (self.badge_side, self.badge_side), Image.Resampling.LANCZOS
            )
            for name in _STEPS
        ]
        self.badge = self.badges[0]
        self.last_badge = None
        self.mark = canvas.create_image(size[0] // 2, size[1] // 2)
        self.back = Button(
            self.win,
            "",
            self.previous,
            color=t.bg,
            ink=t.accent,
            hover=t.hover,
            dim=t.disabled,
            icon="prev",
            pad=8,
            height=34,
            radius=17,
            theme=t,
        )
        self.back.bind("<BackSpace>", self.previous)
        self.win.bind("<Alt-Left>", self.previous)
        title_area = tk.Frame(self.win, bg=t.bg, height=self.px(55 if self.compact else 64))
        title_area.pack(fill="x")
        self.heading = self.label(title_area, "", 32, t.ink)
        self.heading.place(relx=0.5, rely=0.5, anchor="center")
        area = tk.Frame(self.win, bg=t.bg, height=self.px(43 if self.compact else 54))
        area.pack(fill="x")
        self.subtitle = self.label(area, "", 16, t.mute)
        self.subtitle.configure(
            wraplength=self.px(self.width - 32), anchor="center", justify="center"
        )
        self.subtitle.place(relx=0.5, rely=0.38, anchor="center")

    def _form(self):
        t = self.theme
        self.row_h = 42 if self.compact else 50
        self.gap = 8 if self.compact else 10
        self.panel_h = self.row_h * 3 + self.gap * 2
        self.body = tk.Frame(self.win, bg=t.bg, height=self.px(self.panel_h))
        self.body.pack(fill="x", padx=self.px(self.margin))
        self.pages = [tk.Frame(self.body, bg=t.bg) for _ in _STEPS]
        self.options = {}
        self.option_hits = {}
        self.option_styles = {}
        self.form_locales = [None, None]
        self.switches = {}
        self.cards = []
        self.captions = []
        self.titles = []
        self._languages()
        self.picker = ThemePicker(
            self.pages[1], self.scale, self.width - 2 * self.margin, self.panel_h, self.preview
        )
        self.picker.refresh(t, self.locale)
        self.companions = CompanionPicker(
            self.pages[_STEPS.index("companion")], self.scale, self.width - 2 * self.margin,
            self.panel_h, self._companion,
        )
        for page, name in zip(self.pages[_OPTIONS_START:], ("daily", "logon"), strict=True):
            self._option(page, name)

    def _languages(self):
        grid = self.pages[0]
        t = self.theme
        for i, code in enumerate(language.CHOICES):
            column, row = i % 2, i // 2
            host = tk.Frame(grid, bg=t.bg)
            host.place(
                relx=column * 0.5,
                y=self.px(row * (self.row_h + self.gap)),
                x=self.px(self.gap / 2) if column else 0,
                relwidth=0.5,
                width=-self.px(self.gap / 2),
                height=self.px(self.row_h),
            )
            pill = surface(host, t.paper, 14, fill="both", expand=True)
            label = self.label(pill, "", 16, t.ink)
            label.place(relx=0.5, rely=0.5, anchor="center")
            tick = self.label(pill, "", 14, t.primary)
            tick.configure(font=tk_font(15, True, scale=self.scale, family="Segoe UI Symbol"))
            tick.place(relx=1, x=-self.px(10), rely=0.5, anchor="e")
            self.options[code] = (pill, label, tick)
            self.option_hits[pill.master] = code
            pill.configure(takefocus=True, highlightthickness=0)
            # Include the rounded rim and its corner widgets in the hit area.
            pill.master.configure(cursor="hand2")
            pill.master.bind("<Enter>", lambda _, key=code: self._hover(key, True))
            pill.master.bind("<Leave>", lambda _, key=code: self._hover(key, False))
            for event, step in (("<Left>", -1), ("<Right>", 1), ("<Up>", -2), ("<Down>", 2)):
                pill.bind(event, lambda _, idx=i, delta=step: self._move(idx, delta))
            pill.bind("<space>", lambda _, key=code: self.choose(key))
            pill.bind("<Return>", lambda _, key=code: self.choose(key, advance=True))
            pill.bind("<FocusIn>", lambda _, key=code: self._style_choice(key))
            pill.bind("<FocusOut>", lambda _, key=code: self._style_choice(key))
        self.hover = None
        self.win.bind("<Button-1>", self._hit_choice, add="+")

    def _hit_choice(self, event):
        widget = event.widget
        while self.step == 0 and widget is not self.win and widget is not None:
            if widget in self.option_hits:
                return self.choose(self.option_hits[widget])
            widget = widget.master

    def _hover(self, code, active):
        self.hover = code if active else None
        self._style_choice(code)

    def _style_choice(self, code):
        t = self.theme
        pill, label, tick = self.options[code]
        selected = code == self.choice.locale
        outlined = selected or self.win.focus_get() is pill
        locale = self.locale if code == "system" else code
        style = (selected, outlined, locale, self.hover == code and not selected)
        if self.option_styles.get(code) == style:
            return
        self.option_styles[code] = style
        fill = t.hover if self.hover == code else t.paper
        if selected:
            fill = blend(t.paper, t.primary, 0.14 if t.dark else 0.08)
        retint(pill, fill, t.primary if outlined else None)
        label.configure(
            bg=fill,
            fg=t.accent if selected else t.ink,
            font=self.face(15, selected, locale),
            text=self.text("系统默认") if code == "system" else language.NAMES[code],
        )
        tick.configure(bg=fill, fg=t.primary, text="✓" if selected else "")

    def _move(self, index, step):
        return self.choose(language.CHOICES[(index + step) % len(language.CHOICES)])

    def choose(self, code, advance=False):
        self.options[code][0].focus_set()
        if code != self.choice.locale:
            self.choice = replace(self.choice, locale=code)
            self._localize()
            if self.started and not advance:
                self.motion.play("language", 0.16, self._greet)
        if advance:
            self.next_step()
        return "break"

    def _option(self, page, name):
        t = self.theme
        card = surface(page, t.paper, 18, fill="both", expand=True, pady=self.px(6))
        row = tk.Frame(card, bg=t.paper, height=self.px(50 if self.compact else 62))
        row.pack(fill="x")
        title = self.label(row, "", 16, t.ink)
        self.titles.append(title)
        title.place(x=self.px(16), rely=0.5, anchor="w")
        switch = self.button(row, "", lambda: self._toggle(name))
        switch.configure(switch=getattr(self.choice, name))
        switch.place(relx=1, x=-self.px(12), rely=0.5, anchor="e")
        self.switches[name] = switch
        for widget in (row, title):
            widget.configure(cursor="hand2")
            widget.bind("<ButtonRelease-1>", lambda _: switch.invoke())
        line = tk.Frame(card, height=1, bg=blend(t.paper, t.ink, 0.1))
        line.pack(fill="x", padx=self.px(16))
        self.cards.append((card, line, switch))
        caption = self.label(card, "", 14, t.mute)
        caption.configure(wraplength=self.px(self.width - 2 * self.margin - 50), anchor="w")
        caption.pack(fill="both", expand=True, padx=self.px(16))
        self.captions.append(caption)

    def _footer(self):
        t = self.theme
        self.indicator = tk.Canvas(
            self.win, bg=t.bg, width=self.px(art.indicator_width(len(_STEPS))),
            height=self.px(10), bd=0, highlightthickness=0,
        )
        self.indicator.pack(pady=self.px(13 if self.compact else 20))
        self.dot = self.indicator.create_image(0, 0, anchor="nw")
        self.action = Button(
            self.win,
            "",
            self.next_step,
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
        self.action.pack()
        area = tk.Frame(self.win, bg=t.bg, height=self.px(40 if self.compact else 54))
        area.pack(fill="x")
        self.foot = self.label(area, "", 13, t.mute)
        self.foot.configure(
            wraplength=self.px(self.width - 30), justify="center", anchor="center"
        )
        self.foot.place(relx=0.5, rely=0.45, anchor="center")

    def _toggle(self, name):
        value = not getattr(self.choice, name)
        self.choice = replace(self.choice, **{name: value})
        switch = self.switches[name]
        start = switch.switch_position
        if start is None:
            start = float(switch.switch)

        def slide(progress):
            eased = progress * progress * (3 - 2 * progress)
            position = start + (float(value) - start) * eased
            switch.configure(switch=value, switch_position=position if progress < 1 else None)

        self.motion.play(name, 0.145, slide)

    def _companion(self, name):
        self.choice = replace(self.choice, companion=name)

    def preview(self, name):
        """Recolor the draft in place. Other windows only see a successful save."""
        if name == self.choice.appearance or name not in THEMES:
            return
        self.choice = replace(self.choice, appearance=name)
        self.theme = t = _palette(name)
        for widget in (self.win, self.canvas, self.indicator, self.body, *self.pages):
            widget.configure(bg=t.bg)
        for label in (self.heading, self.subtitle, self.foot):
            label.master.configure(bg=t.bg)
            label.configure(bg=t.bg, fg=t.ink if label is self.heading else t.mute)
        self.option_styles.clear()
        for pill, _, _ in self.options.values():
            pill.master.master.configure(bg=t.bg)
        self.picker.refresh(t, self.locale)
        for index, (card, line, switch) in enumerate(self.cards):
            retint(card, t.paper)
            switch.master.configure(bg=t.paper)
            switch.configure(theme=t, bg=t.paper, fg=t.ink, dim=t.disabled, hover=t.hover)
            self.titles[index].configure(bg=t.paper, fg=t.ink)
            self.captions[index].configure(bg=t.paper, fg=t.mute)
            line.configure(bg=blend(t.paper, t.ink, 0.1))
        self.action.configure(
            theme=t, bg=t.primary, fg=t.on_primary, hover=t.pressed, dim=t.disabled
        )
        self.back.configure(theme=t, bg=t.bg, fg=t.accent, hover=t.hover, dim=t.disabled)
        self._dots(self.progress)
        win32.titlebar(self.win, t.dark, t.bg)

    def _localize(self):
        text = self.text
        self.win.title("Inkwing" if self.initial else text("欢迎与设置"))
        welcome = (
            self.region if self.choice.locale == "system" else greetings.greeting(self.locale)
        )
        title = (
            welcome, text("选择外观"), text("选择桌面伙伴"), text("自动检查更新"),
            text("开机自启动"),
        )[self.step]
        subtitle = (
            text("欢迎使用墨翎，请选择界面语言。"),
            text("选一种喜欢的配色，随时可以更改。"),
            text("单击悬浮球打开快捷菜单，双击和它互动。"),
            text("下载和安装始终由你决定。"),
            text("登录后即可使用翻译快捷键。"),
        )[self.step]
        title_size = (38 if self.compact else 43) if not self.step else 30
        self.heading.configure(text=title, font=self.face(title_size, True))
        self.subtitle.configure(text=subtitle, font=self.face(16))
        if not self.step:
            for code in self.options:
                self._style_choice(code)
        elif self.step == 1:
            self.picker.refresh(self.theme, self.locale)
        elif _STEPS[self.step] == "companion":
            self.companions.refresh(self.theme, self.locale, self.choice.companion)
        # Populate the initial forms once. Language previews only touch visible rows.
        option = self.step - _OPTIONS_START
        rows = range(2) if not self.started else ((option,) if option >= 0 else ())
        for index in rows:
            if self.form_locales[index] == self.locale:
                continue
            title_key = ("每天检查一次", "登录 Windows 时启动墨翎")[index]
            self.titles[index].configure(text=text(title_key), font=self.face(16, True))
            info = (
                "只向 GitHub 查询正式版信息，不上传截图、文字或代码。"
                if self.online
                else "当前翻译引擎会暂停自动检查，仍可手动检查。"
            )
            value = text((info, "墨翎会在后台运行，不弹出窗口。仅适用于当前 Windows 账户。")[index])
            if "。" in value[:-1]:
                value = value.replace("。", "。\n", 1)
            self.captions[index].configure(text=value, font=self.face(14))
            self.form_locales[index] = self.locale
        final = self.step == len(_STEPS) - 1
        button = ("开始使用" if self.initial else "保存设置") if final else "下一步"
        if self.step:
            self.back.face = font(self.px(14 * AA), locale=self.locale)
            self.back.configure(text=text("上一步"))
        self.action.face = font(self.px(16 * AA), True, locale=self.locale)
        self.action.configure(text=text(button))
        if final and self.initial:
            tip = (
                "让注释留在代码旁边。" if self.reader else "按 Alt + X 框选文字，在原处看译文。"
            )
        elif not self.initial and self.original.locale != self.choice.locale:
            tip = "语言更改将在下次打开墨翎时生效。"
        else:
            tip = "稍后可在「更新与反馈」中更改。"
        self.foot.configure(text=text(tip), font=self.face(13))

    def _go(self, step):
        old = getattr(self, "step", 0)
        self.direction = (step > old) - (step < old)
        self.from_step = self.progress
        self.from_press = self.press
        self.from_badge = self.badge
        self.step = step
        self._localize()
        if step:
            self.back.place(in_=self.action, x=-self.px(12), rely=0.5, anchor="e")
        else:
            self.back.place_forget()
        self.pages[step].place(x=0, y=0, relwidth=1, relheight=1)
        if old != step:
            self.pages[old].place_forget()
        if self.started:
            self.win.focus_set()
            self.motion.play("page", 0.32, self._pose)
        else:
            self._pose(1.0)

    def previous(self, event=None):
        if self.step:
            self._go(self.step - 1)
        return "break"

    def next_step(self):
        if self.step < len(_STEPS) - 1:
            self._go(self.step + 1)
        else:
            self.accept()

    def _greet(self, progress):
        self.heading.place_configure(y=self.px(5 * (1 - progress) ** 3))

    def _dots(self, position):
        self.progress = position
        self.dots = ImageTk.PhotoImage(
            art.indicator(self.theme, self.scale, position, len(_STEPS)), master=self.indicator
        )
        self.indicator.itemconfigure(self.dot, image=self.dots)

    def _pose(self, progress: float):
        # Only the badge, title and progress dots move. Keep the controls under the pointer.
        # Start a page change at the current size, even when reversing mid-flight.
        if self.direction:
            wave = self.from_press * math.cos(7.6 * progress) + 0.15 * math.sin(7.6 * progress)
        else:
            wave = 0.22 * math.cos(6.6 * progress)
        self.press = math.exp(-4.8 * progress) * wave if progress < 1 else 0
        arriving = 1 - min(1, progress * 1.42)
        offset = arriving**3
        self.heading.place_configure(x=self.px(12 * self.direction * offset))
        self.subtitle.place_configure(x=self.px(8 * self.direction * offset))
        position = self.step + (self.from_step - self.step) * offset
        if self.progress != position or not hasattr(self, "dots"):
            self._dots(position)

        target = self.badges[self.step]
        self.badge = (
            Image.blend(target, self.from_badge, arriving**2)
            if arriving and self.from_badge is not target
            else target
        )
        side = round(self.badge_side * (1 - self.press))
        if self.last_badge != (side, self.step) or self.badge is not target:
            image = self.badge
            if side != self.badge_side:
                image = image.resize((side, side), Image.Resampling.BILINEAR)
            self.frame = ImageTk.PhotoImage(image, master=self.canvas)
            self.canvas.itemconfigure(self.mark, image=self.frame)
            self.last_badge = (side, self.step) if self.badge is target else None
        self.canvas.coords(
            self.mark, self.px(self.width / 2), self.px(self.hero_height / 2 + 38 * self.press)
        )

    def show(self):
        animate = not self.started
        self.started = True
        if animate:
            self.motion.play("page", 0.38, self._pose)
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()
        win32.foreground(win32.get_hwnd(self.win))

    def _default(self, event):
        if event.widget not in self.switches.values() and event.widget is not self.action:
            self.next_step()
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
        if not self.initial and self.original.companion != self.choice.companion:
            self.win.master.event_generate("<<InkwingCompanionChanged>>", when="tail")
        self.close()

    def close(self, event=None):
        if self.repeat:
            self.win.after_cancel(self.repeat)
            self.repeat = None
        self.motion.stop()
        if not self.initial:
            self.win.master.welcome = None
        self.win.destroy()
