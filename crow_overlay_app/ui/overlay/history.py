"""A read-only snapshot of the current session. History never leaves this process."""

import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from crow_overlay_app.config.language import ui
from crow_overlay_app.platform import win32
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.ui.core.forms import InsetForm
from crow_overlay_app.ui.core.theme import ThemeTokens, dpi_scale, tk_font


class History(InsetForm):
    """Keep selection indices stable while live results arrive in the background."""

    def __init__(
        self,
        root: tk.Tk,
        session: TranslationSession,
        theme: ThemeTokens,
        copy_text: Callable[[str], str],
    ) -> None:
        self.items = tuple(session.history)
        self.index = -1
        self.copy_text = copy_text
        self.theme = t = theme
        self.scale = dpi_scale(root)
        work = win32.work_area(*root.winfo_pointerxy())
        self.win = win = tk.Toplevel(root, bg=t.bg, class_="InkwingHistory")
        win.withdraw()
        win.title(ui("墨翎  ·  本次翻译"))
        win.attributes("-topmost", True)
        win.bind("<Escape>", lambda _: win.destroy())
        inner = tk.Frame(win, bg=t.bg)
        inner.pack(fill="both", expand=True, padx=self.px(t.space.lg), pady=self.px(14))
        head = self.header(inner, "history", ui("最近翻译"))
        head.pack(fill="x", pady=(0, self.px(10)))

        def clear() -> None:
            session.history.clear()
            win.destroy()

        if self.items:
            remove = self.button(head, ui("清空"), clear)
            remove.configure(fg=t.danger, hover=t.danger_bg)
            remove.pack(side="right")
            footer = tk.Frame(inner, bg=t.bg)
            footer.pack(side="bottom", fill="x", pady=(self.px(t.space.sm), 0))
            self.copy_button = self.button(footer, ui("复制译文"), self.copy, accent=True)
            self.copy_button.configure(icon="copy")
            self.copy_button.pack(side="right")
            hint = self.label(
                footer, ui("双击复制译文   ·   仅保留最近 20 条，退出后清空"), t.type.caption, t.mute
            )
            hint.configure(wraplength=self.px(234))
            hint.pack(side="left")
            self.build_list(inner)
            self.select(0)
        else:
            blank = self.group(inner, fill="both", expand=True)
            self.label(blank, ui("暂无记录"), t.type.body, t.mute).pack(expand=True)
        self._fit(work)
        win32.titlebar(win, t.dark, t.bg, transient=True)
        win.deiconify()

    def _fit(self, work: win32.Rect) -> None:
        """Measure before mapping. Leave room for native borders and the title bar."""
        left, top, right, bottom = work
        win = self.win
        win.update_idletasks()
        limit = max(1, bottom - top - self.px(64))
        if self.items:
            rows = int(self.listing.cget("height"))
            while rows > 1 and win.winfo_reqheight() > limit:
                rows -= 1
                self.listing.configure(height=rows)
                win.update_idletasks()
        width = min(self.px(432 if self.items else 304), max(1, right - left - self.px(40)))
        height = min(limit, win.winfo_reqheight() if self.items else self.px(144))
        minimum = height - self.px(36) if self.items else height
        win.minsize(min(width, self.px(404)), max(1, minimum))
        x = left + max(0, (right - left - width - self.px(16)) // 2)
        y = top + max(0, (bottom - top - height - self.px(40)) // 2)
        win.geometry(f"{width}x{height}+{x}+{y}")

    def _scrollable(self, text: tk.Text) -> None:
        """Keep native wheel and keyboard scrolling, revealing a bar only on overflow."""
        bar = ttk.Scrollbar(text.master, orient="vertical", command=text.yview)

        def sync(first: str, last: str) -> None:
            if text.winfo_height() <= 1:
                # A withdrawn one-pixel viewport would inflate the first measurement.
                return
            if float(first) > 0 or float(last) < 1:
                if not bar.winfo_manager():
                    bar.pack(side="right", fill="y", padx=(self.px(4), 0))
                bar.set(first, last)
            elif bar.winfo_manager():
                bar.pack_forget()

        text.configure(yscrollcommand=sync)
        text.pack(side="left", fill="both", expand=True)

    def build_list(self, parent: tk.Frame) -> None:
        t = self.theme
        options = dict(
            bg=t.paper, fg=t.ink, font=self.text_font(t.type.body), bd=0,
            highlightthickness=0, width=1, exportselection=False,
        )
        group = self.group(parent, padding=8)
        self.listing = listing = tk.Text(
            group, height=min(4, len(self.items)), wrap="none", cursor="hand2", takefocus=True,
            spacing1=self.px(5), spacing3=self.px(5), **options,
        )
        self._scrollable(listing)
        listing.insert("1.0", "\n".join("  " + " ".join(text.split()) for _, text in self.items))
        listing.tag_configure("active", foreground=t.accent, background=t.hint)
        listing.configure(state="disabled")
        listing.bind("<Button-1>", self.pick)
        listing.bind("<Double-Button-1>", self.copy)
        listing.bind("<B1-Motion>", lambda _: "break")
        listing.bind("<Return>", self.copy)
        listing.bind("<Up>", lambda _: self.select(self.index - 1))
        listing.bind("<Down>", lambda _: self.select(self.index + 1))
        listing.bind("<Home>", lambda _: self.select(0))
        listing.bind("<End>", lambda _: self.select(len(self.items) - 1))
        listing.focus_set()
        card = self.group(parent, padding=12, fill="both", expand=True, pady=(self.px(10), 0))
        self.preview = preview = tk.Text(card, height=5, wrap="word", **options)
        self._scrollable(preview)
        preview.tag_configure("caption", foreground=t.mute, font=self.text_font(t.type.caption))
        preview.tag_configure("gap", spacing1=self.px(9))
        preview.tag_configure("result", font=tk_font(t.type.body, True, scale=self.scale))

    def pick(self, event: tk.Event) -> str:
        self.listing.focus_set()
        row = self.listing.index(f"@0,{event.y}").split(".")[0]
        return self.select(int(row) - 1)

    def select(self, index: int) -> str:
        row = self.index = min(len(self.items) - 1, max(0, index))
        self.listing.tag_remove("active", "1.0", "end")
        self.listing.tag_add("active", f"{row + 1}.0", f"{row + 2}.0")
        self.listing.see(f"{row + 1}.0")
        original, result = self.items[row]
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        if original:
            self.preview.insert("end", ui("原文") + "\n", "caption")
            self.preview.insert("end", original + "\n", ())
        self.preview.insert("end", ui("译文") + "\n", ("caption", "gap") if original else "caption")
        self.preview.insert("end", result, "result")
        self.preview.yview_moveto(0)
        self.preview.configure(state="disabled")
        self.copy_button.configure(text=ui("复制译文"))
        return "break"

    def copy(self, event: tk.Event | None = None) -> str:
        if self.index >= 0:
            self.copy_text(self.items[self.index][1])
            self.copy_button.configure(text=ui("已复制译文"))
        return "break"


def open_history(
    root: tk.Tk,
    session: TranslationSession,
    theme: ThemeTokens,
    copy_text: Callable[[str], str],
) -> tk.Toplevel:
    return History(root, session, theme, copy_text).win
