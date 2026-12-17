"""Build and retint the five wizard pages on their owning Tk thread."""

import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass

from PIL import Image, ImageTk

from crow_overlay_app.config import language
from crow_overlay_app.paths import ICON
from crow_overlay_app.platform import win32
from crow_overlay_app.ui.core.controls import Button, retint, surface
from crow_overlay_app.ui.core.drawing import AA
from crow_overlay_app.ui.core.theme import (
    ThemeTokens, blend, dpi_scale, font, px, tk_font, ui_family,
)
from crow_overlay_app.ui.dialogs import welcome_art as art
from crow_overlay_app.ui.dialogs.companion_picker import CompanionPicker
from crow_overlay_app.ui.dialogs.theme_picker import ThemePicker

STEPS = ("language", "appearance", "companion", "refresh", "startup")


@dataclass(frozen=True, slots=True)
class WelcomeActions:
    """User intents supplied by the owner. Widgets never persist preferences."""

    previous: Callable[[], str]
    advance: Callable[[], None]
    language: Callable[[str, bool], str]
    appearance: Callable[[str], None]
    companion: Callable[[str], None]
    toggle: Callable[[str], None]


@dataclass(slots=True)
class OptionCard:
    """Keep one switch and its localized captions together."""

    panel: tk.Frame
    line: tk.Frame
    switch: Button
    title: tk.Label
    caption: tk.Label
    locale: str | None = None

    def retint(self, t: ThemeTokens) -> None:
        retint(self.panel, t.paper)
        self.switch.master.configure(bg=t.paper)
        self.switch.configure(theme=t, bg=t.paper, fg=t.ink, dim=t.disabled, hover=t.hover)
        self.title.configure(bg=t.paper, fg=t.ink)
        self.caption.configure(bg=t.paper, fg=t.mute)
        self.line.configure(bg=blend(t.paper, t.ink, 0.1))


class WelcomeView:
    """Keep each page alive during navigation so a new choice needs no rebuild."""

    def __init__(
        self, win: tk.Tk | tk.Toplevel, theme: ThemeTokens, actions: WelcomeActions,
        *, locale: str, daily: bool, logon: bool,
    ) -> None:
        self.win, self.theme, self.actions = win, theme, actions
        self.locale = locale
        self.scale = dpi_scale(win)
        self.bounds = win32.work_area(*win.winfo_pointerxy())
        left, top, right, bottom = self.bounds
        available = (bottom - top) / self.scale
        self.compact = available < 669
        self.hero_height = (
            max(50, min(art.HEIGHT, round(available - 428))) if self.compact else art.HEIGHT
        )
        self.width = min(art.WIDTH, round((right - left) / self.scale) - 18)
        self.margin = 52 if self.width >= 550 else 18
        win.title("Inkwing")
        win.configure(bg=theme.bg)
        win.resizable(False, False)
        if ICON.is_file():
            win.iconbitmap(str(ICON))
        self._header()
        self._form(daily, logon)
        self._footer()
        win.bind("<Return>", self._default)

    def px(self, value: float) -> int:
        return px(value, self.scale)

    def face(
        self, size: int, bold: bool = False, locale: str | None = None
    ) -> tuple[str, int, str]:
        return tk_font(size, bold, scale=self.scale, family=ui_family(locale or self.locale))

    def _label(self, parent: tk.Frame, size: int, ink: str) -> tk.Label:
        return tk.Label(
            parent, fg=ink, bg=parent["bg"], bd=0, anchor="w", justify="left",
            padx=0, pady=0, font=self.face(size),
        )

    def center(self) -> None:
        win, t = self.win, self.theme
        left, top, right, bottom = self.bounds
        win32.titlebar(win, t.dark, t.bg)
        win.update_idletasks()
        x = left + max(0, (right - left - win.winfo_reqwidth()) // 2)
        y = top + max(0, (bottom - top - win.winfo_reqheight() - self.px(34)) // 2)
        win.geometry(f"+{x}+{y}")

    def _header(self) -> None:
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
        self.back = Button(
            self.win,
            "",
            self.actions.previous,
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
        self.back.bind("<BackSpace>", lambda _: self.actions.previous())
        self.win.bind("<Alt-Left>", lambda _: self.actions.previous())
        title_area = tk.Frame(self.win, bg=t.bg, height=self.px(55 if self.compact else 64))
        title_area.pack(fill="x")
        self.heading = self._label(title_area, 32, t.ink)
        self.heading.place(relx=0.5, rely=0.5, anchor="center")
        area = tk.Frame(self.win, bg=t.bg, height=self.px(43 if self.compact else 54))
        area.pack(fill="x")
        self.subtitle = self._label(area, 16, t.mute)
        self.subtitle.configure(
            wraplength=self.px(self.width - 32), anchor="center", justify="center"
        )
        self.subtitle.place(relx=0.5, rely=0.38, anchor="center")

    def _form(self, daily: bool, logon: bool) -> None:
        t = self.theme
        self.row_h = 42 if self.compact else 50
        self.gap = 8 if self.compact else 10
        self.panel_h = self.row_h * 3 + self.gap * 2
        self.body = tk.Frame(self.win, bg=t.bg, height=self.px(self.panel_h))
        self.body.pack(fill="x", padx=self.px(self.margin))
        self.pages = [tk.Frame(self.body, bg=t.bg) for _ in STEPS]
        self.options: dict[str, tuple[tk.Frame, tk.Label, tk.Label]] = {}
        self.option_hits: dict[tk.Misc, str] = {}
        self.option_styles: dict[str, tuple[bool, bool, str, bool]] = {}
        self.hover: str | None = None
        self.selected_locale = "system"
        self._languages()
        width = self.width - 2 * self.margin
        self.picker = ThemePicker(
            self.pages[STEPS.index("appearance")], self.scale, width, self.panel_h,
            self.actions.appearance,
        )
        self.picker.refresh(t, self.locale)
        self.companions = CompanionPicker(
            self.pages[STEPS.index("companion")], self.scale, width, self.panel_h,
            self.actions.companion,
        )
        self.cards = {
            "daily": self._option(self.pages[STEPS.index("refresh")], "daily", daily),
            "logon": self._option(self.pages[STEPS.index("startup")], "logon", logon),
        }

    def _languages(self) -> None:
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
            label = self._label(pill, 16, t.ink)
            label.place(relx=0.5, rely=0.5, anchor="center")
            tick = self._label(pill, 14, t.primary)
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
            pill.bind("<space>", lambda _, key=code: self.actions.language(key, False))
            pill.bind("<Return>", lambda _, key=code: self.actions.language(key, True))
            pill.bind("<FocusIn>", lambda _, key=code: self._style_choice(key))
            pill.bind("<FocusOut>", lambda _, key=code: self._style_choice(key))
        self.win.bind("<Button-1>", self._hit_choice, add="+")

    def _hit_choice(self, event: tk.Event) -> str | None:
        if not self.pages[0].winfo_manager():
            return None
        widget = event.widget
        while widget is not self.win and widget is not None:
            if widget in self.option_hits:
                return self.actions.language(self.option_hits[widget], False)
            widget = widget.master
        return None

    def _hover(self, code: str, active: bool) -> None:
        self.hover = code if active else None
        self._style_choice(code)

    def _style_choice(self, code: str) -> None:
        t = self.theme
        pill, label, tick = self.options[code]
        selected = code == self.selected_locale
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
            text=language.localized(self.locale, "系统默认") if code == "system" else language.NAMES[code],
        )
        tick.configure(bg=fill, fg=t.primary, text="✓" if selected else "")

    def _move(self, index: int, step: int) -> str:
        target = language.CHOICES[(index + step) % len(language.CHOICES)]
        return self.actions.language(target, False)

    def _option(self, page: tk.Frame, name: str, enabled: bool) -> OptionCard:
        t = self.theme
        card = surface(page, t.paper, 18, fill="both", expand=True, pady=self.px(6))
        row = tk.Frame(card, bg=t.paper, height=self.px(50 if self.compact else 62))
        row.pack(fill="x")
        title = self._label(row, 16, t.ink)
        title.place(x=self.px(16), rely=0.5, anchor="w")
        switch = Button(
            row, "", lambda: self.actions.toggle(name), color=t.paper, ink=t.ink,
            hover=t.hover, dim=t.disabled, size=t.type.small, height=t.size.button_height,
            radius=t.radius.button, pad=t.space.xs, theme=t,
        )
        switch.configure(switch=enabled)
        switch.place(relx=1, x=-self.px(12), rely=0.5, anchor="e")
        for widget in (row, title):
            widget.configure(cursor="hand2")
            widget.bind("<ButtonRelease-1>", lambda _: switch.invoke())
        line = tk.Frame(card, height=1, bg=blend(t.paper, t.ink, 0.1))
        line.pack(fill="x", padx=self.px(16))
        caption = self._label(card, 14, t.mute)
        caption.configure(wraplength=self.px(self.width - 2 * self.margin - 50), anchor="w")
        caption.pack(fill="both", expand=True, padx=self.px(16))
        return OptionCard(card, line, switch, title, caption)

    def _footer(self) -> None:
        t = self.theme
        self.indicator = tk.Canvas(
            self.win, bg=t.bg, width=self.px(art.indicator_width(len(STEPS))),
            height=self.px(10), bd=0, highlightthickness=0,
        )
        self.indicator.pack(pady=self.px(13 if self.compact else 20))
        self.action = Button(
            self.win,
            "",
            self.actions.advance,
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
        self.foot = self._label(area, 13, t.mute)
        self.foot.configure(
            wraplength=self.px(self.width - 30), justify="center", anchor="center"
        )
        self.foot.place(relx=0.5, rely=0.45, anchor="center")

    def retheme(self, t: ThemeTokens) -> None:
        self.theme = t
        for widget in (self.win, self.canvas, self.indicator, self.body, *self.pages):
            widget.configure(bg=t.bg)
        for label in (self.heading, self.subtitle, self.foot):
            label.master.configure(bg=t.bg)
            label.configure(bg=t.bg, fg=t.ink if label is self.heading else t.mute)
        self.option_styles.clear()
        for pill, _, _ in self.options.values():
            pill.master.master.configure(bg=t.bg)
        self.picker.refresh(t, self.locale)
        for card in self.cards.values():
            card.retint(t)
        self.action.configure(
            theme=t, bg=t.primary, fg=t.on_primary, hover=t.pressed, dim=t.disabled
        )
        self.back.configure(theme=t, bg=t.bg, fg=t.accent, hover=t.hover, dim=t.disabled)
        win32.titlebar(self.win, t.dark, t.bg)

    def show_page(self, old: int, step: int) -> None:
        if step:
            self.back.place(in_=self.action, x=-self.px(12), rely=0.5, anchor="e")
        else:
            self.back.place_forget()
        self.pages[step].place(x=0, y=0, relwidth=1, relheight=1)
        if old != step:
            self.pages[old].place_forget()

    def navigation(self, step: int, button: str, tip: str) -> None:
        if step:
            self.back.face = font(self.px(14 * AA), locale=self.locale)
            self.back.configure(text=language.localized(self.locale, "上一步"))
        self.action.face = font(self.px(16 * AA), True, locale=self.locale)
        self.action.configure(text=button)
        self.foot.configure(text=tip, font=self.face(13))

    def refresh_languages(self, selected: str) -> None:
        self.selected_locale = selected
        for code in self.options:
            self._style_choice(code)

    def _default(self, event: tk.Event) -> str:
        if event.widget is not self.action and all(
            event.widget is not card.switch for card in self.cards.values()
        ):
            self.actions.advance()
        return "break"
