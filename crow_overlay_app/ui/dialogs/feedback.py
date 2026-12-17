"""In-memory feedback drafts. Only a user action may open a mail client or GitHub."""

import os
import tkinter as tk
from collections.abc import Callable
from tkinter import messagebox
from urllib.parse import quote, urlencode

from crow_overlay_app.config.language import ui
from crow_overlay_app.platform import win32
from crow_overlay_app.ui.core.controls import Segmented
from crow_overlay_app.ui.core.forms import InsetForm
from crow_overlay_app.ui.core.theme import dpi_scale, theme_name, tokens

FEEDBACK_EMAIL = "1123892928@qq.com"
ISSUES = "https://github.com/Gary-KU/Inkwing/issues/new"


def _draft(body: str, email: str) -> str:
    """Keep untrusted text inside encoded query fields, never in headers or paths."""
    if email:
        fields = {"subject": ui("墨翎使用反馈"), "body": body.replace("\n", "\r\n")}
        base = f"mailto:{email}"
    else:
        fields = {"title": body.split("\n", 1)[0][:70], "body": body}
        base = ISSUES
    return base + "?" + urlencode(fields, quote_via=quote)


class Feedback(InsetForm):
    """Keep a single draft and selection while changing its destination."""

    def __init__(self, root: tk.Tk, on_close: Callable[[], None]) -> None:
        self.on_close = on_close
        self.win = win = tk.Toplevel(root, class_="InkwingFeedback")
        win.withdraw()
        self.theme = t = tokens(theme_name())
        self.scale = dpi_scale(root)
        gap, margin = self.px(t.space.lg), self.px(24)
        left, top, right, bottom = win32.work_area(*root.winfo_pointerxy())
        win.title(ui("墨翎  ·  使用反馈"))
        win.resizable(False, False)
        win.configure(bg=t.bg, padx=margin, pady=margin)
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", self.close)
        self.header(win, "feedback", ui("哪里用起来不顺手？")).pack(fill="x", pady=(0, gap))
        if FEEDBACK_EMAIL:
            options = (ui("邮件草稿"), ui("GitHub 公开反馈"))
            self.mode = Segmented(
                win, options, options[0], self.select, t, width=t.size.form_width, height=36
            )
            self.mode.pack(pady=(0, self.px(t.space.md)))
        else:
            tk.Frame(win, bg=t.bg, width=self.px(t.size.form_width), height=1).pack()

        card = self.group(win)
        self.body = tk.Text(
            card,
            height=6 if bottom - top >= self.px(540) else 3,
            spacing3=self.px(2),
            width=1,
            wrap="word",
            undo=True,
            maxundo=50,
            bd=0,
            highlightthickness=0,
            bg=t.paper,
            fg=t.ink,
            selectbackground=t.primary,
            selectforeground=t.on_primary,
            insertbackground=t.accent,
            font=self.text_font(t.type.input),
        )
        self.body.pack(fill="both")
        self.body.bind("<Tab>", lambda event: self._tab(event.widget.tk_focusNext()))
        self.body.bind("<Shift-Tab>", lambda event: self._tab(event.widget.tk_focusPrev()))
        tk.Frame(card, bg=t.line, height=1).pack(fill="x", pady=self.px(t.space.md))
        # Reserve the localized warning's natural height so actions stay in place.
        self.public_notice = ui(
            "预览时内容会发给 GitHub 并出现在浏览器地址中。提交后公开，请移除敏感信息。"
        )
        notices = tk.Frame(card, bg=t.paper)
        notices.pack(fill="x")
        notices.columnconfigure(0, weight=1)
        self.notice = self.label(notices, self.public_notice, t.type.small, t.mute)
        self.notice.configure(wraplength=self.px(t.size.form_width - 32))
        self.notice.grid(sticky="ew")
        notices.rowconfigure(0, minsize=self.notice.winfo_reqheight())

        bar = tk.Frame(win, bg=t.bg)
        bar.pack(fill="x", pady=(gap, 0))
        self.copy = self.button(bar, ui("复制反馈"), self.copy_text, accent=True)
        self.copy.configure(icon="copy")
        self.copy.pack(side="left")
        self.action = self.button(
            bar, ui("打开邮件草稿"), self.preview, primary=True, width=128
        )
        self.action.pack(side="right")
        self.button(bar, ui("取消"), self.close, width=64).pack(side="right", padx=self.px(8))
        self.body.bind("<<Modified>>", self.edited)
        self.select()
        win32.titlebar(win, t.dark, t.bg, transient=True)
        win.update_idletasks()
        x = left + max(0, (right - left - win.winfo_reqwidth()) // 2)
        y = top + max(0, (bottom - top - win.winfo_reqheight()) // 2)
        win.geometry(f"+{x}+{y}")

    @staticmethod
    def _tab(next_widget: tk.Misc) -> str:
        next_widget.focus_set()
        return "break"

    def show(self) -> None:
        """Reopen the current draft without replacing its text or selection."""
        self.win.deiconify()
        self.win.lift()
        self.body.focus_force()

    def close(self, event: tk.Event | None = None) -> None:
        self.on_close()
        self.win.destroy()

    def select(self, _label=None) -> None:
        self.email = FEEDBACK_EMAIL if FEEDBACK_EMAIL and self.mode.current() == 0 else ""
        if self.email:
            note = ui("收件人 {0}。请在邮件应用中确认发送，勿附敏感信息。", self.email)
            title = ui("打开邮件草稿")
        else:
            note = self.public_notice
            title = ui("在 GitHub 预览")
        self.notice.configure(text=note)
        self.action.configure(text=title)

    def edited(self, event) -> None:
        if self.body.edit_modified():
            self.body.edit_modified(False)
            self.copy.configure(text=ui("复制反馈"), icon="copy")

    def text(self) -> str:
        value = self.body.get("1.0", "end-1c").strip()
        if not value:
            messagebox.showinfo(self.win.title(), ui("请先输入反馈。"), parent=self.win)
            self.body.focus_set()
        return value

    def copy_text(self) -> bool:
        value = self.text()
        if not value:
            return False
        try:
            self.win.clipboard_clear()
            self.win.clipboard_append(value)
        except tk.TclError:
            messagebox.showwarning(
                self.win.title(), ui("无法复制，请手动选择文字。"), parent=self.win
            )
            return False
        self.copy.configure(text=ui("已复制 ✓"), icon=None)
        return True

    def preview(self) -> None:
        body = self.text()
        if not body:
            return
        url = _draft(body, self.email)
        if len(url) > 1800:
            if (
                not messagebox.askokcancel(
                    self.win.title(),
                    ui("内容较长，要复制反馈并打开空白草稿吗？请自行粘贴并确认。"),
                    parent=self.win,
                )
                or not self.copy_text()
            ):
                return
            url = f"mailto:{self.email}" if self.email else ISSUES
        try:
            os.startfile(url)
        except OSError:
            messagebox.showwarning(
                self.win.title(),
                ui("无法打开，请复制反馈并手动发送至 {0}。", self.email or ISSUES),
                parent=self.win,
            )
        else:
            self.win.iconify()
