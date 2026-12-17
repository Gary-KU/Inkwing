"""Coordinate first launch, a private settings draft and the shared welcome wizard."""

import tkinter as tk
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from tkinter import messagebox

from crow_overlay_app.config import greetings, language, settings
from crow_overlay_app.platform import startup, win32
from crow_overlay_app.ui.core.theme import THEMES, ThemeTokens, blend, theme_name, tokens
from crow_overlay_app.ui.dialogs.welcome_motion import WelcomeMotion
from crow_overlay_app.ui.dialogs.welcome_view import STEPS, WelcomeActions, WelcomeView
from crow_overlay_app.updates import jobs

_EVENT = r"Local\InkwingWelcome"
_SKIP = {"--verify", "--test", "--offline", "--capture", "--startup"}


def _palette(name: str) -> ThemeTokens:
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
    def load(cls) -> "Choices":
        return cls(
            language.preference(), settings.read_flag(settings.AUTO_UPDATES), startup.enabled(),
            theme_name(), settings.read_choice(settings.COMPANION, settings.COMPANIONS),
        )

    def save(self, original: "Choices", first: bool) -> None:
        if self.locale not in language.CHOICES:
            raise ValueError(self.locale)
        if self.appearance not in THEMES:
            raise ValueError(self.appearance)

        def apply_startup() -> None:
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


def before_launch(args: Sequence[str], *, reader: bool = False) -> bool:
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

        def check_repeat() -> None:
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


class Welcome:
    """Keep the first-run and reopened wizards on the Tk thread that created them."""

    def __init__(
        self,
        win: tk.Tk | tk.Toplevel,
        *,
        initial: bool = False,
        reader: bool = False,
        saved: Callable[[Choices, Choices], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        self.win = win
        self.initial, self.reader = initial, reader
        self.saved, self.on_close = saved, on_close
        self.online = jobs.online()
        self.original = self.choice = Choices.load()
        self.system = language.system_language()
        self.region = greetings.local_greeting()
        self.accepted = False
        self.repeat: str | None = None
        self.started = False
        self.step = 0
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", self.close)
        actions = WelcomeActions(
            previous=self.previous, advance=self.next_step, language=self.choose,
            appearance=self.preview, companion=self._companion, toggle=self._toggle,
        )
        self.view = WelcomeView(
            win, _palette(self.choice.appearance), actions, locale=self.locale,
            daily=self.choice.daily, logon=self.choice.logon,
        )
        self.motion = WelcomeMotion(self.view)
        self._localize()
        self.view.show_page(0, 0)
        self.view.center()

    @property
    def locale(self) -> str:
        return self.system if self.choice.locale == "system" else self.choice.locale

    def text(self, key: str) -> str:
        return language.localized(self.locale, key)

    def choose(self, code: str, advance: bool = False) -> str:
        self.view.options[code][0].focus_set()
        if code != self.choice.locale:
            self.choice = replace(self.choice, locale=code)
            self._localize()
            if self.started and not advance:
                self.motion.greet()
        if advance:
            self.next_step()
        return "break"

    def _toggle(self, name: str) -> None:
        value = not getattr(self.choice, name)
        self.choice = replace(self.choice, **{name: value})
        self.motion.toggle(name, self.view.cards[name].switch, value)

    def _companion(self, name: str) -> None:
        self.choice = replace(self.choice, companion=name)

    def preview(self, name: str) -> None:
        """Recolor the draft in place. Other windows only see a successful save."""
        if name == self.choice.appearance or name not in THEMES:
            return
        self.choice = replace(self.choice, appearance=name)
        self.view.retheme(_palette(name))
        self.motion.redraw_indicator()

    def _localize(self) -> None:
        view = self.view
        view.locale = self.locale
        step = STEPS[self.step]
        text = self.text
        self.win.title("Inkwing" if self.initial else text("欢迎与设置"))
        if step == "language":
            title = self.region if self.choice.locale == "system" else greetings.greeting(self.locale)
            subtitle = "欢迎使用墨翎，请选择界面语言。"
            view.refresh_languages(self.choice.locale)
        elif step == "appearance":
            title, subtitle = text("选择外观"), "选一种喜欢的配色，随时可以更改。"
            view.picker.refresh(view.theme, self.locale)
        elif step == "companion":
            title, subtitle = text("选择桌面伙伴"), "单击悬浮球打开快捷菜单，双击和它互动。"
            view.companions.refresh(view.theme, self.locale, self.choice.companion)
        elif step == "refresh":
            title, subtitle = text("自动检查更新"), "下载和安装始终由你决定。"
        else:
            title, subtitle = text("开机自启动"), "登录后即可使用翻译快捷键。"
        size = (38 if view.compact else 43) if not self.step else 30
        view.heading.configure(text=title, font=view.face(size, True))
        view.subtitle.configure(text=text(subtitle), font=view.face(16))
        # Prepare both rows before showing the window, then localize only visible rows.
        if not self.started or step == "refresh":
            self._option_text("daily")
        if not self.started or step == "startup":
            self._option_text("logon")
        final = self.step == len(STEPS) - 1
        button = ("开始使用" if self.initial else "保存设置") if final else "下一步"
        if final and self.initial:
            tip = (
                "让注释留在代码旁边。" if self.reader else "按 Alt + X 框选文字，在原处看译文。"
            )
        elif not self.initial and self.original.locale != self.choice.locale:
            tip = "语言更改将在下次打开墨翎时生效。"
        else:
            tip = "稍后可在「更新与反馈」中更改。"
        view.navigation(self.step, text(button), text(tip))

    def _option_text(self, name: str) -> None:
        card = self.view.cards[name]
        if card.locale == self.locale:
            return
        if name == "daily":
            title = "每天检查一次"
            info = (
                "只向 GitHub 查询正式版信息，不上传截图、文字或代码。"
                if self.online
                else "当前翻译引擎会暂停自动检查，仍可手动检查。"
            )
        else:
            title = "登录 Windows 时启动墨翎"
            info = "墨翎会在后台运行，不弹出窗口。仅适用于当前 Windows 账户。"
        value = self.text(info)
        if "。" in value[:-1]:
            value = value.replace("。", "。\n", 1)
        card.title.configure(text=self.text(title), font=self.view.face(16, True))
        card.caption.configure(text=value, font=self.view.face(14))
        card.locale = self.locale

    def _go(self, step: int) -> None:
        old, self.step = self.step, step
        self._localize()
        self.view.show_page(old, step)
        if self.started:
            self.win.focus_set()
        self.motion.turn(step, animate=self.started)

    def previous(self) -> str:
        if self.step:
            self._go(self.step - 1)
        return "break"

    def next_step(self) -> None:
        if self.step < len(STEPS) - 1:
            self._go(self.step + 1)
        else:
            self.accept()

    def show(self) -> None:
        if not self.started:
            self.started = True
            self.motion.reveal()
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()
        win32.foreground(win32.get_hwnd(self.win))

    def accept(self) -> None:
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
        if self.saved:
            self.saved(self.original, self.choice)
        self.close()

    def close(self, event: tk.Event | None = None) -> None:
        if self.repeat:
            self.win.after_cancel(self.repeat)
            self.repeat = None
        self.motion.stop()
        if self.on_close:
            self.on_close()
        self.win.destroy()
