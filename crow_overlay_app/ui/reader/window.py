"""Assemble the reader's widgets and manage its Tk interpreter and native handles."""

import sys
import tkinter as tk
from collections.abc import Callable
from tkinter import messagebox

from PIL import Image, ImageTk

from crow_overlay_app.code_reader.annotations import Explanation
from crow_overlay_app.code_reader.controller import CodeReaderController
from crow_overlay_app.config.language import model_title, ui
from crow_overlay_app.paths import ICON
from crow_overlay_app.platform import shortcut as crow_shortcut
from crow_overlay_app.platform import win32
from crow_overlay_app.ui.core.controls import Button, Opacity, Segmented, retint, surface
from crow_overlay_app.ui.core.forms import header_icon
from crow_overlay_app.ui.core.menu import Menu
from crow_overlay_app.ui.core.theme import (
    SYMBOL_FAMILY,
    blend,
    dpi_scale,
    font,
    palette,
    px,
    save_theme,
    theme_name,
    tk_font,
    tokens,
)
from crow_overlay_app.ui.host import AppHost
from crow_overlay_app.ui.reader.actions import VIEWS, ReaderActions
from crow_overlay_app.ui.reader.editor import CodeEditorPane
from crow_overlay_app.ui.reader.hud import InlineHUD
from crow_overlay_app.ui.reader.inline import Inline, grab_region
from crow_overlay_app.ui.reader.selection import CodeSelection
from crow_overlay_app.ui.reader.settings import ReaderSettings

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
    """Own one reader's widgets, controller and action bindings on the Tk thread."""

    def __init__(
        self, root: tk.Tk, event: int | None = None, capture_event: int | None = None
    ) -> None:
        self.root = root
        self.settings: tk.Toplevel | None = None
        self.theme_menu = Menu(root)
        self.host = AppHost(
            root,
            self.close,
            reader=True,
            busy=lambda: bool(
                self.controller.job or self.controller.selection or self.theme_menu.visible()
            ),
        )
        self.hud = InlineHUD(self)
        self.inline = Inline(root, self.hud)
        self.controller = CodeReaderController(self, event, capture_event)
        self.inline.on_change = self.controller.detach_hud
        self.service, self.model_name, self.effort = self.controller.load_profile()
        self.actions = ReaderActions(self)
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
        root.bind("<Escape>", self.actions.escape)
        root.bind("<Map>", self.reader_mapped)
        self.build_reader()
        root.bind("<Activate>", self.actions.activated, add="+")
        self.editor.replace(SAMPLE)
        self.editor.finish(DEMO, demo=True)
        self.host.observe(self.theme, self.switch_theme)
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

    def sync_key(self, force: bool = False) -> None:
        """Refresh shortcut feedback on the controller's existing polling schedule."""
        self.actions.sync_key(force=force)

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
        self._paint_logo()
        self.divider.configure(bg=t.line)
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
            fg=t.ink if self.actions.key_active else t.mute,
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
        retint(self.document, t.paper, blend(t.bg, t.line, 0.62), t.specular)
        self.notice.configure(bg=t.paper)
        self.rule.configure(bg=t.line)
        self.summary_icon.configure(bg=t.paper, fg=t.accent)
        self.summary.configure(bg=t.paper, fg=t.ink)
        retint(self.metadata, t.hint)
        self.meta.configure(bg=t.hint, fg=t.accent)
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

    def _model_label(self) -> str:
        # Keep the center control fixed even for long custom model IDs.
        display = model_title(self.model_name)
        name = display[:28]
        face = font(self.t.type.body)
        while len(name) > 1 and face.getlength(name + ("…" if name != display else "")) > 112:
            name = name[:-1]
        return (name + "…" if name != display else name) + "  ∨"

    def _paint_logo(self) -> None:
        self.logo.image = header_icon(self.left, self.t, self.scale, "code")
        self.logo.configure(bg=self.t.bg, image=self.logo.image)

    def _toolbar(self) -> None:
        t, space = self.t, self.t.space
        self.header = tk.Frame(self.shell, bg=t.bg)
        self.header.pack(fill="x", padx=self.size(space.xl), pady=self.size(space.lg))
        self.left = tk.Frame(self.header, bg=t.bg)
        self.left.pack(side="left")
        self.logo = tk.Label(self.left, bg=t.bg, bd=0)
        if ICON.exists():
            side = self.size(t.size.segment_height)
            with Image.open(ICON) as icon:
                self.mark = ImageTk.PhotoImage(icon.resize((side, side), Image.Resampling.LANCZOS))
        self._paint_logo()
        self.logo.pack(side="left", padx=(0, self.size(space.md)))
        self.title = self.label(self.left, ui("代码解读"), t.ink, 20, True)
        self.title.pack(side="left", padx=(0, self.size(space.md)))
        self.model_btn = self.button(
            self.left,
            self._model_label(),
            self.actions.model_menu,
            icon="model",
            pad=space.sm,
            pill=True,
        )
        self.actions.bind_hint(self.model_btn, ui("切换模型或打开模型设置"))
        self.tabs = Segmented(
            self.header,
            VIEWS,
            VIEWS[0],
            self.actions.switch_view,
            self.theme,
            width=174,
            height=t.size.segment_height,
        )
        self.right = tk.Frame(self.header, bg=t.bg)
        self.right.pack(side="right")
        self.tool_buttons = []
        for icon, caption, command in self.actions.tools():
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
            self.actions.bind_hint(button, caption)
            self.tool_buttons.append(button)
        self.capture_button, self.paste_button, self.copy, self.clear_button = self.tool_buttons
        self.divider = tk.Frame(self.right, width=1, height=self.size(18), bg=t.line)
        self.divider.pack(side="left", padx=self.size(space.xs))
        self.hud_button = self.button(
            self.right, ui("原位提示"), self.controller.toggle_hud, plain=True, pad=space.sm
        )
        self.sync_hud()
        for part in (self.header, self.left, self.right):
            part.bind("<Configure>", self._position_tabs)

    def _position_tabs(self, _event: tk.Event) -> None:
        """Center the tabs until a long localized title or model needs the space."""
        width = self.header.winfo_width()
        gap = self.size(self.t.space.sm)
        left = self.left.winfo_reqwidth() + gap
        right = width - self.right.winfo_reqwidth() - gap
        if right <= left:
            return
        tabs = min(self.tabs.winfo_reqwidth(), right - left)
        x = max(left, min((width - tabs) // 2, right - tabs))
        self.tabs.place(x=x, rely=0.5, anchor="w", width=tabs)

    def _footer(self) -> None:
        t, space = self.t, self.t.space
        self.footer = tk.Frame(self.shell, bg=t.bg)
        self.footer.pack(
            side="bottom", fill="x", padx=self.size(space.xl), pady=self.size(space.lg)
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
            self.actions.appearance_menu,
            plain=True,
            icon="appearance",
            pad=space.sm,
            min_width=t.size.button_height,
        )
        self.theme_button.configure(fg=t.ink)
        self.tool_buttons.append(self.theme_button)
        self.actions.bind_hint(self.theme_button, ui("切换外观"))
        self.opacity_label = self.label(self.footer, "", t.mute, t.type.small)
        self.opacity_label.pack(side="left", padx=(self.size(space.xs), self.size(space.sm)))
        self.opacity_scale = Opacity(
            self.footer, self.alpha, self.actions.opacity, t.primary, t.line
        )
        self.opacity_scale.pack(side="left", padx=(0, self.size(space.sm)))
        self.key_btn = self.button(
            self.footer, "Alt + C", self.actions.toggle_key, plain=True, pad=space.sm, min_width=108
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
        self.document = surface(
            self.shell, t.paper, radius=t.radius.card, specular=t.specular,
            border=blend(t.bg, t.line, 0.62), fill="both", expand=True, padx=self.size(space.xl),
        )
        self.notice = tk.Frame(self.document, bg=t.paper)
        self.notice.pack(fill="x", padx=self.size(space.xs), pady=self.size(space.xs))
        self.summary_icon = self.label(self.notice, "✦", t.accent, t.type.title)
        self.summary_icon.configure(
            font=tk_font(t.type.title, scale=self.scale, family=SYMBOL_FAMILY)
        )
        self.summary_icon.pack(side="left", padx=(self.size(space.md), self.size(space.sm)))
        self.metadata = surface(
            self.notice, t.hint, radius=t.radius.notice, side="right", padx=self.size(space.sm)
        )
        self.meta = self.label(self.metadata, "", t.accent, t.type.caption)
        self.meta.pack(padx=self.size(space.sm))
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
        self.rule = tk.Frame(self.document, height=1, bg=t.line)
        self.rule.pack(fill="x", padx=self.size(space.md))
        self.editor = CodeEditorPane(self)
        win32.titlebar(self.root, t.dark, t.bg)

    def configure_service(self, provider: str | None = None) -> None:
        if self.settings:
            self.show()
        elif not self.controller.job:
            dialog = ReaderSettings(self)
            if provider:
                dialog.choose(provider)

    def reader_mapped(self, event: tk.Event) -> None:
        """Retire notes when returning to the editor, leaving the reader capturable."""
        if event.widget is self.root and self.root.state() != "iconic":
            self.controller.clear_hud()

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

    def close(self) -> None:
        self.host.close()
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
    reader: CodeReaderWindow | None = None
    try:
        if existing and event:
            win32.signal(request if capture else event)
            return
        root = tk.Tk()
        if capture:
            root.withdraw()
            win32.signal(request)
        reader = CodeReaderWindow(root, event, request)
        if not {"--verify", "--test"}.intersection(sys.argv):
            reader.host.start(defer_companion=capture)
            if capture:
                def attach(event: tk.Event) -> None:
                    if event.widget is root and root.state() == "normal":
                        reader.host.attach_companion()

                root.bind("<Map>", attach, add="+")
        root.mainloop()
    finally:
        if reader is not None:
            reader.host.close()
        for handle in (event, request):
            if handle:
                win32.close_handle(handle)


if __name__ == "__main__":
    main()
