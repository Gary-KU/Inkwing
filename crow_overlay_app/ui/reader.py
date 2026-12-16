"""Windows top-level assembly for the optional code reader."""

import sys
import time
import tkinter as tk
from tkinter import messagebox

from PIL import Image, ImageTk

from crow_overlay_app.paths import ICON
from crow_overlay_app.platform import win32, shortcut as crow_shortcut
from crow_overlay_app.code_reader.controller import CodeReaderController
from crow_overlay_app.ui.editor import CodeEditorPane
from crow_overlay_app.ui.reader_selection import CodeSelection
from crow_overlay_app.ui.menu import Menu
from crow_overlay_app.ui.controls import Button, Opacity, surface, titlebar
from crow_overlay_app.ui.models import Settings
from crow_overlay_app.ui.inline import Inline, grab_region
from crow_overlay_app.ui.hud import Companion
from crow_overlay_app.ui.theme import THEMES, theme_name, save_theme, palette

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
    summary="读取传感器数据，结果通过指针写回。返回值用来报告成功或失败。",
    comments={
        2: "先检查输出指针，避免把空指针传给底层驱动。",
        5: "底层接口把读数写入 *value，返回的状态码保存在 ret 中。",
        6: "原样返回负数错误码，方便调用方区分失败原因。",
    },
)


class CodeReaderWindow:
    """Compose a Tk window and connect user actions to its controller."""

    def __init__(self, root: tk.Tk, event=None, capture_event=None):
        self.root = root
        self.settings = None
        self.theme_menu = Menu(root)
        self.inline = Inline(root)
        self.companion = Companion(self)
        self.controller = CodeReaderController(self, event, capture_event)
        self.inline.on_change = self.controller.detach_hud
        self.service, self.model_name, self.effort = self.controller.load_profile()
        self.shortcut_since = time.monotonic()
        self.last_key = None
        self.theme = theme_name()
        self.last_theme_check = time.monotonic()
        self.alpha = tk.IntVar(value=95 if self.theme == THEMES[0] else 98)
        root.title("小乌鸦  ·  代码解读")
        icon = ICON
        if icon.exists():
            root.iconbitmap(str(icon))
        root.geometry("888x654")
        root.minsize(795, 525)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", self.escape)
        root.bind("<Map>", self.exclude)
        self.build_reader()
        self.editor.replace(SAMPLE)
        self.editor.finish(DEMO, demo=True)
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

    def set_hud_switch(self, enabled: bool) -> None:
        self.hud_button.configure(switch=enabled, fg=self.ink if enabled else self.mute)

    @property
    def notes_cache(self):
        return self.controller.notes_cache

    @property
    def viewing(self) -> bool:
        return self.editor.viewing

    def view(self, use_notes: bool) -> None:
        self.editor.view(use_notes)

    def check_theme(self) -> None:
        if time.monotonic() - self.last_theme_check > 1.1 and self.root.state() != "withdrawn":
            self.last_theme_check = time.monotonic()
            self.switch_theme(theme_name())

    def appearance_menu(self):
        rows = [
            dict(
                kind="radio",
                label=n,
                selected=n == self.theme,
                command=lambda n=n: self.switch_theme(n, save=True),
            )
            for n in THEMES
        ]
        button = self.theme_button
        self.theme_menu.open(
            rows, self.theme, button.winfo_rootx(), button.winfo_rooty() + button.winfo_height() + 5
        )

    def switch_theme(self, name, save=False):
        if (
            name == self.theme
            or self.settings
            or self.controller.selection
            or self.controller.job
            or self.controller.hud_pending
            or self.controller.capture_timer
            or self.companion.win
        ):
            return
        if save:
            try:
                save_theme(name)
            except OSError:
                self.status.configure(text="无法保存外观设置。")
                return
        source, result, demo = self.editor.text(), self.editor.result, self.editor.demo
        capture, viewing = self.controller.capture_info, self.viewing
        caret = self.editor.source.index("insert")
        offset = self.editor.box.yview()[0]
        self.editor.dispose()
        self.shell.destroy()
        self.theme = name
        self.build_reader()
        self.editor.replace(source, capture)
        if result:
            self.editor.finish(result, demo=demo)
            if not viewing:
                self.editor.view(False)
        self.editor.source.mark_set("insert", caret)
        self.editor.box.yview_moveto(offset)
        self.sync_key(force=True)

    def build_reader(self) -> None:
        self.shell = root = tk.Frame(self.root)
        self.shell.pack(fill="both", expand=True)
        icon = ICON
        self.dark, soft = self.theme == THEMES[1], self.theme == THEMES[2]
        for attr, color in palette(self.theme).items():
            setattr(self, attr, color)
        self.pressed = ("#1050c8", "#89efb7", "#0f5437")[THEMES.index(self.theme)]
        self.frost = ("#ffffff", self.line, "#f7ebdb")[THEMES.index(self.theme)]
        self.root.configure(bg=self.bg)
        root.configure(bg=self.bg)
        header = tk.Frame(root, bg=self.bg)
        header.pack(fill="x", padx=22, pady=(15, 13))
        if icon.exists():
            self.mark = ImageTk.PhotoImage(
                Image.open(icon).resize((32, 32), Image.Resampling.LANCZOS)
            )
            tk.Label(header, image=self.mark, bg=self.bg, bd=0).pack(side="left", padx=(0, 10))
        self.label(header, "代码解读", self.ink, 21, True).pack(side="left")
        self.theme_button = self.button(
            header, self.theme, self.appearance_menu, icon="appearance", pad=11
        )
        self.theme_button.pack_configure(padx=(15, 0))
        self.theme_button.configure(fg=self.accent, bg=self.paper)
        self.model_btn = self.button(
            header, "模型设置", self.configure_service, "right", icon="tune", plain=True
        )
        self.model_btn.configure(fg=self.ink)
        tk.Frame(header, width=1, height=19, bg=self.line).pack(side="right", padx=9)
        self.hud_button = self.button(
            header, "原位提示", self.controller.toggle_hud, "right", plain=True, pad=10
        )
        self.sync_hud()
        self.key_btn = self.button(
            header, "Alt + C", self.toggle_key, "right", plain=True, pad=9, min_width=111
        )
        self.key_btn.configure(switch=False)
        tk.Frame(root, height=1, bg=self.frost).pack(fill="x")
        self.footer = tk.Frame(root, bg=self.bg)
        self.footer.pack(side="bottom", fill="x", padx=22, pady=(15, 17))
        self.action = self.button(
            self.footer, "生成注释", self.controller.generate, "right", icon="spark", min_width=118
        )
        self.project = self.button(
            self.footer,
            "贴回行尾",
            self.controller.project_notes,
            "right",
            icon="crop",
            primary=True,
        )
        self.project.pack_forget()
        self.opacity_label = self.label(self.footer, "", self.ink, 14)
        self.opacity_label.pack(side="left", padx=(0, 8))
        self.opacity_scale = Opacity(self.footer, self.alpha, self.opacity, self.primary, self.line)
        self.opacity_scale.pack(side="left", padx=(0, 15))
        tk.Frame(self.footer, width=1, height=16, bg=self.line).pack(side="left", padx=(0, 15))
        self.status = self.label(self.footer, "", self.mute, 13)
        self.status.configure(justify="left", anchor="w", wraplength=355)
        self.status.pack(fill="x", expand=True, side="left")
        self.status.bind(
            "<Configure>", lambda e: self.status.configure(wraplength=max(135, e.width - 6))
        )
        bar = tk.Frame(root, bg=self.bg)
        bar.pack(fill="x", padx=21, pady=(14, 12))
        tabs = surface(bar, self.tile, radius=17 if soft else 11, side="left")
        self.original = self.button(
            tabs, "源代码", lambda: self.view(False), tab=True, min_width=99
        )
        self.annotated = self.button(
            tabs, "中文注释", lambda: self.view(True), tab=True, min_width=103
        )
        self.copy = self.button(
            bar, "复制", lambda: self.editor.copy_text(), "right", icon="copy", plain=True, pad=10
        )
        self.clear_button = self.button(
            bar, "清空", lambda: self.editor.clear(), "right", icon="clear", plain=True, pad=10
        )
        tk.Frame(bar, width=1, height=18, bg=self.line).pack(side="right", padx=7)
        self.paste_button = self.button(
            bar, "粘贴", lambda: self.editor.paste(), "right", icon="paste", plain=True, pad=11
        )
        self.capture_button = self.button(
            bar, "框选代码", self.controller.capture, "right", icon="crop", plain=True, pad=10
        )
        for button in (self.paste_button, self.capture_button, self.copy):
            button.configure(fg=self.ink)
        self.meta = self.label(bar, "", self.mute, 13)
        self.meta.pack(side="left", padx=13)
        self.notice = surface(
            root,
            self.hint,
            radius=16 if soft else 12,
            border=self.frost,
            fill="x",
            padx=20,
            pady=(0, 12),
        )
        self.summary_icon = self.label(
            self.notice, "✦", "#feb125" if soft else "#9465f7" if not self.dark else self.accent, 23
        )
        self.summary_icon.pack(side="left", padx=(12, 8))
        self.summary = self.label(self.notice, "", self.ink, 16)
        self.summary.configure(justify="left", anchor="w", wraplength=680, pady=9)
        self.summary.pack(side="left", fill="x", expand=True, padx=(2, 10))
        self.summary.bind(
            "<Configure>", lambda e: self.summary.configure(wraplength=max(200, e.width - 6))
        )
        self.editor = CodeEditorPane(self)
        titlebar(self.root, self.dark, self.bg)

    def configure_service(self):
        if self.settings:
            self.show()
        elif not self.controller.job:
            Settings(self)

    def opacity(self, value):
        self.root.attributes("-alpha", int(value) / 100)
        self.opacity_label.configure(text=f"不透明度 {int(value)}%")

    def exclude(self, event):
        # Do not let a live translation region re-OCR the code window.
        if event.widget is self.root and self.root.state() != "iconic":
            self.controller.clear_hud()
            win32.set_capture(win32.get_hwnd(self.root))

    def button(
        self,
        parent,
        text,
        callback,
        side="left",
        *,
        icon=None,
        primary=False,
        tab=False,
        plain=False,
        pad=14,
        min_width=0,
    ):
        color = self.primary if primary else parent["bg"] if plain else self.tile
        ink = self.on_primary if primary else self.mute if plain or tab else self.ink
        b = Button(
            parent,
            text,
            callback,
            color=color,
            ink=ink,
            dim=self.mute,
            icon=icon,
            hover=self.pressed if primary else self.hover,
            pad=pad,
            min_width=min_width,
            size=15 if tab else 14,
            height=34 if tab else 37,
            radius=18 if self.theme == THEMES[2] else 8 if self.dark else 10,
            bold=primary or tab,
        )
        b.pack(side=side, padx=0 if tab or plain else 4)
        return b

    def label(self, parent, text, fg, size, bold=False):
        return tk.Label(
            parent,
            text=text,
            fg=fg,
            bg=parent["bg"],
            bd=0,
            font=("Microsoft YaHei UI", -size, "bold" if bold else "normal"),
        )

    def busy(self, on):
        state = "disabled" if on else "normal"
        for w in (
            self.capture_button,
            self.paste_button,
            self.clear_button,
            self.project,
            self.editor.source,
            self.original,
            self.model_btn,
            self.hud_button,
            self.theme_button,
        ):
            w.configure(state=state)
        self.annotated.configure(state="normal" if not on and self.editor.result else "disabled")
        self.action.configure(
            text="取消" if on else ("编辑源码" if self.viewing else "生成注释"),
            icon=None if on else ("back" if self.viewing else "spark"),
        )

    def toggle_key(self):
        try:
            crow_shortcut.set_enabled(not crow_shortcut.enabled())
        except OSError:
            self.status.configure(text="无法保存快捷键偏好。")
            return
        self.shortcut_since = time.monotonic()
        self.sync_key(force=True)

    def sync_key(self, force=False):
        enabled = crow_shortcut.enabled()
        active = enabled and self.controller.hotkey.active()
        pending = enabled and not active and time.monotonic() - self.shortcut_since < 0.8
        state = enabled, active, pending
        if not force and state == self.last_key:
            return
        previous, self.last_key = self.last_key, state
        text = "Alt + C" if active or not enabled else "注册中" if pending else "已占用"
        self.key_btn.configure(text=text, switch=active, fg=self.ink if active else self.mute)
        if enabled and not active and not pending:
            self.status.configure(text="Alt + C 被占用，释放后会自动重试。")
        elif not self.controller.job and (force or (previous and previous[1] != active)):
            self.status.configure(
                text="Alt + C 已启用，翻译或解读运行时可用。"
                if active
                else "正在注册 Alt + C…"
                if pending
                else "Alt + C 已关闭。"
            )

    def show(self):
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

    def escape(self, event):
        if self.controller.job:
            self.controller.generate()
        elif self.controller.selection:
            self.controller.end_selection()
        else:
            self.root.iconify()
        return "break"

    def close(self) -> None:
        self.theme_menu.close()
        self.editor.dispose()
        self.controller.close()
        # The reader owns this Tk interpreter. Stop its queued callbacks
        # before destroying the settings and editor widgets together.
        for timer in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.tk.call("after", "cancel", timer)
        self.root.destroy()


# Preserve the entry class for existing callers.
Reader = CodeReaderWindow


def main() -> None:
    win32.enable_dpi_awareness()
    capture = "--capture" in sys.argv
    if capture:
        supplied = next((s for s in sys.argv if s.startswith("--ticket=")), None)
        ticket = (
            int(supplied.split("=", 1)[1]) if supplied else crow_shortcut.captures.request(True)
        )
        if ticket != crow_shortcut.captures.current():
            return
    request, _ = win32.create_event(r"Local\CrowCodeReaderCapture", capture)
    event, existing = win32.create_event(r"Local\CrowCodeReaderShow")
    if existing and event:
        win32.signal(request if capture else event)
        return
    root = tk.Tk()
    if capture:
        root.withdraw()
        win32.signal(request)
    CodeReaderWindow(root, event, request)
    root.mainloop()
    for handle in (event, request):
        if handle:
            win32.close_handle(handle)


if __name__ == "__main__":
    main()
