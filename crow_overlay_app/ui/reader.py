"""Windows top-level assembly for the optional code reader."""

import sys
import time
import tkinter as tk
from collections.abc import Callable
from tkinter import messagebox

from PIL import Image, ImageTk

from crow_overlay_app.code_reader.annotations import Explanation
from crow_overlay_app.code_reader.controller import CodeReaderController
from crow_overlay_app.config.language import model_title, ui
from crow_overlay_app.config.providers import PRESETS
from crow_overlay_app.paths import ICON
from crow_overlay_app.platform import shortcut as crow_shortcut
from crow_overlay_app.platform import win32
from crow_overlay_app.ui.appearance import watch_theme
from crow_overlay_app.ui.controls import Button, Opacity, Segmented, retint, surface
from crow_overlay_app.ui.editor import CodeEditorPane
from crow_overlay_app.ui.hud import InlineHUD
from crow_overlay_app.ui.inline import Inline, grab_region
from crow_overlay_app.ui.menu import Menu
from crow_overlay_app.ui.preferences import language_row, sound_row
from crow_overlay_app.ui.reader_selection import CodeSelection
from crow_overlay_app.ui.reader_settings import ReaderSettings
from crow_overlay_app.ui.theme import (
    SYMBOL_FAMILY,
    THEMES,
    dpi_scale,
    font,
    palette,
    px,
    save_theme,
    theme_name,
    tk_font,
    tokens,
)
from crow_overlay_app.ui.updater import Updates, support_row

VIEWS = (ui("源代码"), ui("中文注释"))
KEY_CHECK_SECONDS = 0.3

SAMPLE = """static int read_sensor(int *value) {
    if (value == NULL)
        return -EINVAL;

    int ret = sensor_read(value);
    if (ret < 0)
        return ret;
    return 0;
}"""
DEMO = dict(
    language="C",
    summary=ui("读取传感器数据，结果通过指针写回。返回值用来报告成功或失败。"),
    comments={
        2: ui("先检查输出指针，避免把空指针传给底层驱动。"),
        5: ui("底层接口把读数写入 *value，返回的状态码保存在 ret 中。"),
        6: ui("原样返回负数错误码，方便调用方区分失败原因。"),
    },
)


class CodeReaderWindow:
    """Compose a Tk window and connect user actions to its controller."""

    def __init__(
        self, root: tk.Tk, event: int | None = None, capture_event: int | None = None
    ) -> None:
        self.root = root
        self.settings = None
        self.theme_menu = Menu(root)
        self.updates = Updates(
            root,
            self.close,
            reader=True,
            busy=lambda: (
                self.controller.job or self.controller.selection or self.theme_menu.visible()
            ),
        )
        self.inline = Inline(root)
        self.hud = InlineHUD(self)
        self.controller = CodeReaderController(self, event, capture_event)
        self.inline.on_change = self.controller.detach_hud
        self.service, self.model_name, self.effort = self.controller.load_profile()
        self.shortcut_since = time.monotonic()
        self.last_key = None
        self._next_key_check = 0.0
        self._key_activity = False
        self._set_palette(theme_name())
        self.scale = dpi_scale(root)
        self.alpha = tk.IntVar(root, value=self.t.reader_alpha)
        root.title(ui("墨翎  ·  代码解读"))
        icon = ICON
        if icon.exists():
            root.iconbitmap(str(icon))
        left, top, right, bottom = win32.work_area(0, 0)
        width = min(self.size(968), right - left - self.size(24))
        height = min(self.size(680), bottom - top - self.size(62))
        root.geometry(f"{width}x{height}")
        root.minsize(min(self.size(864), width), min(self.size(480), height))
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", self.escape)
        root.bind("<Map>", self.exclude)
        self.build_reader()
        root.bind("<Activate>", self._activated, add="+")
        self.editor.replace(SAMPLE)
        self.editor.finish(DEMO, demo=True)
        self.theme_watch = watch_theme(self.root, self.switch_theme, self.theme)
        self.controller.start()

    def set_status(self, text: str) -> None:
        self.status.configure(text=text)

    def confirm_hud(self, title: str, message: str) -> bool:
        return messagebox.askyesno(title, message, parent=self.root)

    def open_selection(self, ticket: int, auto: bool) -> CodeSelection:
        return CodeSelection(self.controller, ticket, auto)

    grab_region = staticmethod(grab_region)

    def dismiss_hud(self) -> None:
        self.controller.dismiss_hud()

    def sync_hud(self) -> None:
        self.controller.sync_hud()
        self.model_btn.configure(text=self._model_label())

    def set_hud_switch(self, enabled: bool) -> None:
        self.hud_button.configure(switch=enabled, fg=self.ink if enabled else self.mute)

    @property
    def notes_cache(self) -> dict[bytes, Explanation]:
        return self.controller.notes_cache

    @property
    def viewing(self) -> bool:
        return self.editor.viewing

    def view(self, use_notes: bool) -> None:
        self.editor.view(use_notes)

    def _menu(self, button: Button, rows: list[dict]) -> None:
        self.theme_menu.open(
            rows,
            self.theme,
            button.winfo_rootx(),
            button.winfo_rooty() + button.winfo_height() + self.size(self.t.space.xs),
        )

    def appearance_menu(self) -> None:
        rows = [
            dict(
                kind="radio",
                label=name,
                selected=name == self.theme,
                command=lambda name=name: self.switch_theme(name, save=True),
            )
            for name in THEMES
        ]
        rows.extend(
            (
                dict(kind="separator"),
                language_row(self.root),
                support_row(self.root),
                dict(kind="separator"),
                sound_row(self.root),
            )
        )
        self._menu(self.theme_button, rows)

    def model_menu(self) -> None:
        if self.settings:
            self.show()
            return
        models = self.controller.available_models()
        rows = [
            dict(
                kind="radio",
                label=model_title(name),
                literal=True,
                selected=name == self.model_name,
                command=lambda name=name: self.controller.select_model(name),
            )
            for name in models
            if name
        ]
        if rows:
            rows.append(dict(kind="separator"))
        rows.extend(
            [
                dict(
                    kind="command",
                    label=ui("切换提供商"),
                    children=lambda: [
                        dict(
                            kind="command",
                            label=provider,
                            command=lambda name=provider: self.configure_service(name),
                        )
                        for provider in PRESETS
                    ],
                ),
                dict(kind="command", label=ui("模型设置…"), command=self.configure_service),
            ]
        )
        self._menu(self.model_btn, rows)

    def switch_theme(self, name: str, save: bool = False) -> None:
        """Retint in place so Tk preserves text, selections, undo history and focus."""
        if tokens(name).name == self.theme:
            return
        if save:
            try:
                save_theme(name)
            except OSError:
                self.set_status(ui("无法保存外观设置。"))
                return
        self.theme_menu.close()
        self._set_palette(name)
        t = self.t
        for widget in (self.root, self.shell, self.header, self.left, self.right, self.footer):
            widget.configure(bg=t.bg)
        self.title.configure(bg=t.bg, fg=t.ink)
        self.logo.configure(bg=t.bg)
        self.tabs.set_theme(self.theme)
        for widget in self.tool_buttons:
            widget.configure(theme=self.theme, bg=t.bg, fg=t.ink, hover=t.hover, dim=t.mute)
        self.model_btn.configure(theme=self.theme, bg=t.well, fg=t.ink, hover=t.hover, dim=t.mute)
        self.hud_button.configure(
            theme=self.theme,
            bg=t.bg,
            fg=t.ink if self.controller.hud_enabled else t.mute,
            hover=t.hover,
            dim=t.mute,
        )
        self.key_btn.configure(
            theme=self.theme,
            bg=t.bg,
            fg=t.ink if self.last_key and self.last_key[1] else t.mute,
            hover=t.hover,
            dim=t.mute,
        )
        self.project.configure(
            theme=self.theme, bg=t.primary, fg=t.on_primary, hover=t.pressed, dim=t.mute
        )
        self.action.configure(
            theme=self.theme,
            bg=t.paper if self.viewing else t.primary,
            fg=t.accent if self.viewing else t.on_primary,
            hover=t.hover if self.viewing else t.pressed,
            dim=t.mute,
        )
        self.status.configure(bg=t.bg, fg=t.mute)
        self.opacity_label.configure(bg=t.bg, fg=t.mute)
        self.opacity_scale.set_theme(t.primary, t.line)
        retint(self.notice, t.hint, specular=t.specular)
        self.summary_icon.configure(bg=t.hint, fg=t.summary_icon)
        self.summary.configure(bg=t.hint, fg=t.ink)
        self.meta.configure(bg=t.hint, fg=t.mute)
        self.editor.retint()
        win32.titlebar(self.root, t.dark, t.bg)

    def _set_palette(self, name: str) -> None:
        self.t = tokens(name)
        self.theme, self.dark = self.t.name, self.t.dark
        # Settings and the HUD use the same colors as their host window.
        for attribute, color in palette(self.theme).items():
            setattr(self, attribute, color)

    def size(self, value: float) -> int:
        return px(value, self.scale)

    def _switch_view(self, value: str) -> None:
        if self.controller.job or (value == VIEWS[1] and not self.editor.result):
            self.tabs.set(VIEWS[int(self.viewing)])
            if not self.controller.job:
                self.set_status(ui("点击「生成注释」后可查看中文注释。"))
            return
        self.editor.view(value == VIEWS[1])

    def _model_label(self) -> str:
        # Keep the center control fixed even for long custom model IDs.
        display = model_title(self.model_name)
        name = display[:28]
        face = font(self.t.type.body)
        while len(name) > 1 and face.getlength(name + ("…" if name != display else "")) > 112:
            name = name[:-1]
        return (name + "…" if name != display else name) + "  ∨"

    def _hint(self, button: Button, caption: str) -> None:
        """Show the purpose of icon-only actions on pointer or keyboard focus."""

        def enter(event):
            if self.controller.job or button.disabled:
                return
            self._prior_status = self.status["text"]
            self._shown_hint = caption
            self.set_status(caption)

        def leave(event):
            if self.status["text"] == caption and getattr(self, "_shown_hint", None) == caption:
                self.set_status(self._prior_status)
            self._shown_hint = None

        for event in ("<Enter>", "<FocusIn>"):
            button.bind(event, enter, add="+")
        for event in ("<Leave>", "<FocusOut>"):
            button.bind(event, leave, add="+")

    def _toolbar(self) -> None:
        t, space = self.t, self.t.space
        self.header = tk.Frame(self.shell, bg=t.bg)
        self.header.pack(fill="x", padx=self.size(space.lg), pady=self.size(space.md))
        for column in (0, 2):
            self.header.columnconfigure(column, weight=1, uniform="wing")
        self.left = tk.Frame(self.header, bg=t.bg)
        self.left.grid(row=0, column=0, sticky="w")
        self.logo = tk.Label(self.left, bg=t.bg, bd=0)
        if ICON.exists():
            side = self.size(t.size.segment_height)
            with Image.open(ICON) as icon:
                self.mark = ImageTk.PhotoImage(icon.resize((side, side), Image.Resampling.LANCZOS))
            self.logo.configure(image=self.mark)
            self.logo.pack(side="left", padx=(0, self.size(space.sm)))
        self.title = self.label(self.left, ui("代码解读"), t.ink, t.type.code, True)
        self.title.pack(side="left", padx=(0, self.size(space.sm)))
        self.model_btn = self.button(
            self.left, self._model_label(), self.model_menu, icon="model", pad=space.sm, pill=True
        )
        self._hint(self.model_btn, ui("切换模型或打开模型设置"))
        self.tabs = Segmented(
            self.header,
            VIEWS,
            VIEWS[0],
            self._switch_view,
            self.theme,
            width=174,
            height=t.size.segment_height,
        )
        self.tabs.grid(row=0, column=1, padx=self.size(space.md))
        self.right = tk.Frame(self.header, bg=t.bg)
        self.right.grid(row=0, column=2, sticky="e")
        self.tool_buttons = []
        tools = (
            ("crop", ui("框选代码"), self.controller.capture),
            ("paste", ui("粘贴代码"), lambda: self.editor.paste()),
            ("copy", ui("复制当前文本"), lambda: self.editor.copy_text()),
            ("clear", ui("清空代码"), lambda: self.editor.clear()),
        )
        for icon, caption, command in tools:
            button = self.button(
                self.right,
                "",
                command,
                icon=icon,
                plain=True,
                pad=space.sm,
                min_width=t.size.button_height,
            )
            button.configure(fg=t.ink)
            self._hint(button, caption)
            self.tool_buttons.append(button)
        self.capture_button, self.paste_button, self.copy, self.clear_button = self.tool_buttons
        self.hud_button = self.button(
            self.right, ui("原位提示"), self.controller.toggle_hud, plain=True, pad=space.sm
        )
        self.sync_hud()

    def _footer(self) -> None:
        t, space = self.t, self.t.space
        self.footer = tk.Frame(self.shell, bg=t.bg)
        self.footer.pack(
            side="bottom", fill="x", padx=self.size(space.lg), pady=self.size(space.md)
        )
        self.action = self.button(
            self.footer,
            ui("生成注释"),
            self.controller.generate,
            "right",
            icon="spark",
            min_width=112,
        )
        self.project = self.button(
            self.footer,
            ui("贴回行尾"),
            self.controller.project_notes,
            "right",
            icon="crop",
            primary=True,
        )
        self.project.pack_forget()
        self.theme_button = self.button(
            self.footer,
            "",
            self.appearance_menu,
            plain=True,
            icon="appearance",
            pad=space.sm,
            min_width=t.size.button_height,
        )
        self.theme_button.configure(fg=t.ink)
        self.tool_buttons.append(self.theme_button)
        self._hint(self.theme_button, ui("切换外观"))
        self.opacity_label = self.label(self.footer, "", t.mute, t.type.small)
        self.opacity_label.pack(side="left", padx=(self.size(space.xs), self.size(space.sm)))
        self.opacity_scale = Opacity(self.footer, self.alpha, self.opacity, t.primary, t.line)
        self.opacity_scale.pack(side="left", padx=(0, self.size(space.sm)))
        self.key_btn = self.button(
            self.footer, "Alt + C", self.toggle_key, plain=True, pad=space.sm, min_width=108
        )
        self.key_btn.configure(switch=False)
        self.status = self.label(self.footer, "", t.mute, t.type.small)
        self.status.configure(anchor="w", justify="left", wraplength=self.size(325))
        self.status.pack(side="left", fill="x", expand=True, padx=self.size(space.sm))
        self.status.bind(
            "<Configure>",
            lambda e: self.status.configure(
                wraplength=max(self.size(110), e.width - self.size(space.xs))
            ),
        )

    def build_reader(self) -> None:
        t, space = self.t, self.t.space
        self.root.configure(bg=t.bg)
        self.shell = tk.Frame(self.root, bg=t.bg)
        self.shell.pack(fill="both", expand=True)
        self._toolbar()
        self._footer()
        self.notice = surface(
            self.shell,
            t.hint,
            radius=t.radius.notice,
            specular=t.specular,
            fill="x",
            padx=self.size(space.lg),
            pady=(0, self.size(space.md)),
        )
        self.summary_icon = self.label(self.notice, "✦", t.summary_icon, t.type.title)
        self.summary_icon.configure(
            font=tk_font(t.type.title, scale=self.scale, family=SYMBOL_FAMILY)
        )
        self.summary_icon.pack(side="left", padx=(self.size(space.md), self.size(space.sm)))
        self.meta = self.label(self.notice, "", t.mute, t.type.caption)
        self.meta.pack(side="right", padx=self.size(space.md))
        self.summary = self.label(self.notice, "", t.ink, t.type.input)
        self.summary.configure(
            justify="left", anchor="w", wraplength=self.size(630), pady=self.size(space.sm)
        )
        self.summary.pack(side="left", fill="x", expand=True)
        self.summary.bind(
            "<Configure>",
            lambda e: self.summary.configure(
                wraplength=max(self.size(160), e.width - self.size(space.xs))
            ),
        )
        self.editor = CodeEditorPane(self)
        win32.titlebar(self.root, t.dark, t.bg)

    def configure_service(self, provider: str | None = None) -> None:
        if self.settings:
            self.show()
        elif not self.controller.job:
            dialog = ReaderSettings(self)
            if provider:
                dialog.choose(provider)

    def opacity(self, value: int) -> None:
        self.root.attributes("-alpha", int(value) / 100)
        self.opacity_label.configure(text=ui("不透明度 {0}%", int(value)))

    def exclude(self, event: tk.Event) -> None:
        # Do not let a live translation region re-OCR the code window.
        if event.widget is self.root and self.root.state() != "iconic":
            self.controller.clear_hud()
            win32.set_capture(win32.get_hwnd(self.root))

    def button(
        self,
        parent: tk.Misc,
        text: str,
        callback: Callable[[], object],
        side: str = "left",
        *,
        icon: str | None = None,
        primary: bool = False,
        tab: bool = False,
        plain: bool = False,
        pad: int = 14,
        min_width: int = 0,
        pill: bool = False,
    ) -> Button:
        t = self.t
        color = self.primary if primary else parent["bg"] if plain else self.tile
        ink = self.on_primary if primary else self.mute if plain or tab else self.ink
        button = Button(
            parent,
            text,
            callback,
            color=color,
            ink=ink,
            dim=self.mute,
            icon=icon,
            hover=t.pressed if primary else t.hover,
            pad=pad,
            min_width=min_width,
            size=t.type.input if tab else t.type.body,
            height=t.size.button_height,
            radius=t.size.button_height // 2 if pill else t.radius.button,
            theme=t,
            icon_only=not text and bool(icon),
            bold=primary or tab,
        )
        button.pack(side=side, padx=0 if tab or plain else self.size(t.space.xs))
        return button

    def label(self, parent: tk.Misc, text: str, fg: str, size: int, bold: bool = False) -> tk.Label:
        return tk.Label(
            parent,
            text=text,
            fg=fg,
            bg=parent["bg"],
            bd=0,
            font=tk_font(size, bold, scale=self.scale),
        )

    def busy(self, on: bool) -> None:
        state = "disabled" if on else "normal"
        for widget in (
            self.capture_button,
            self.paste_button,
            self.clear_button,
            self.project,
            self.editor.source,
            self.tabs,
            self.model_btn,
            self.hud_button,
            self.theme_button,
        ):
            widget.configure(state=state)
        self.action.configure(
            text=ui("取消") if on else (ui("编辑源码") if self.viewing else ui("生成注释")),
            icon=None if on else ("back" if self.viewing else "spark"),
        )

    def toggle_key(self) -> None:
        try:
            crow_shortcut.set_enabled(not crow_shortcut.enabled())
        except OSError:
            self.status.configure(text=ui("无法保存快捷键偏好。"))
            return
        self.shortcut_since = time.monotonic()
        self.sync_key(force=True)

    def _activated(self, event: tk.Event) -> None:
        if event.widget is self.root:
            self._next_key_check = 0.0
            self.sync_key()

    def sync_key(self, force: bool = False) -> None:
        """Throttle registry and kernel queries except on user or activity changes."""
        now = time.monotonic()
        activity = self.controller.active
        if not force and activity == self._key_activity and now < self._next_key_check:
            return
        self._key_activity = activity
        self._next_key_check = now + KEY_CHECK_SECONDS
        enabled = crow_shortcut.enabled()
        active = enabled and self.controller.hotkey.active()
        pending = enabled and not active and now - self.shortcut_since < 0.8
        state = enabled, active, pending
        if not force and state == self.last_key:
            return
        previous, self.last_key = self.last_key, state
        text = "Alt + C" if active or not enabled else ui("注册中") if pending else ui("已占用")
        self.key_btn.configure(text=text, switch=active, fg=self.ink if active else self.mute)
        if enabled and not active and not pending:
            self.status.configure(text=ui("Alt + C 被占用，释放后会自动重试。"))
        elif not self.controller.job and (force or (previous and previous[1] != active)):
            self.status.configure(
                text=ui("Alt + C 已启用，翻译或解读运行时可用。")
                if active
                else ui("正在注册 Alt + C…")
                if pending
                else ui("Alt + C 已关闭。")
            )

    def show(self) -> None:
        self.controller.clear_hud()
        self.root.deiconify()
        self.root.lift()
        win32.foreground(win32.get_hwnd(self.root))
        if self.settings:
            self.settings.deiconify()
            self.settings.lift()
            self.settings.focus_force()
        else:
            self.editor.box.focus_force()

    def escape(self, event: tk.Event) -> str:
        if self.controller.job:
            self.controller.generate()
        elif self.controller.selection:
            self.controller.end_selection()
        else:
            self.root.iconify()
        return "break"

    def close(self) -> None:
        if getattr(self, "companion", None):
            self.companion.close()
            self.companion = None
        self.updates.close()
        self.theme_watch.close()
        self.theme_menu.close()
        self.editor.dispose()
        self.controller.close()
        # The reader owns this Tk interpreter. Stop its queued callbacks
        # before destroying the settings and editor widgets together.
        for timer in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.tk.call("after", "cancel", timer)
        self.root.destroy()


def main() -> None:
    """Forward repeat launches or start the single reader process."""
    win32.enable_dpi_awareness()
    capture = "--capture" in sys.argv
    if capture:
        supplied = next((s for s in sys.argv if s.startswith("--ticket=")), None)
        ticket = (
            int(supplied.split("=", 1)[1]) if supplied else crow_shortcut.captures.request(True)
        )
        if ticket != crow_shortcut.captures.current():
            return
    request, _ = win32.create_event(crow_shortcut.READER_CAPTURE_EVENT, capture)
    event, existing = win32.create_event(crow_shortcut.READER_SHOW_EVENT)
    if existing and event:
        win32.signal(request if capture else event)
        return
    root = tk.Tk()
    if capture:
        root.withdraw()
        win32.signal(request)
    reader = CodeReaderWindow(root, event, request)
    if not {"--verify", "--test"}.intersection(sys.argv):
        from crow_overlay_app.ui import companion

        def attach(event=None):
            if event is not None and (event.widget is not root or root.state() != "normal"):
                return
            if getattr(reader, "companion", None) is None:
                reader.companion = companion.attach(root, reader.theme_watch)

        if capture:
            # A capture-only process stays invisible until a real reader is shown.
            root.bind("<Map>", attach, add="+")
        else:
            attach()
    reader.updates.start()
    root.mainloop()
    for handle in (event, request):
        if handle:
            win32.close_handle(handle)


if __name__ == "__main__":
    main()
