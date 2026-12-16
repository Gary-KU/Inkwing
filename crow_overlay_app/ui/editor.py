"""Editable source, read-only annotations, syntax tags and linked line numbers."""

from __future__ import annotations

import re
import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

from crow_overlay_app.code_reader.annotations import annotate, comment_format
from crow_overlay_app.config.providers import LEVELS
from crow_overlay_app.ui.controls import surface

if TYPE_CHECKING:
    from crow_overlay_app.ui.reader import CodeReaderWindow

# A lightweight highlighter. Never evaluate code or use generated code as source.
TOKEN = re.compile(
    r"""(?P<string>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')"""
    r"|(?P<comment>//[^\n]*|#[ \t][^\n]*)"
    r"|(?P<number>\b(?:0x[\da-fA-F]+|\d+(?:\.\d+)?)\b)"
    r"|(?P<keyword>\b(?:auto|bool|break|case|char|class|const|continue|def|do|"
    r"double|elif|else|enum|except|export|false|False|float|for|from|fn|func|"
    r"function|if|import|in|int|interface|let|long|new|None|null|NULL|private|"
    r"public|return|self|size_t|static|struct|switch|true|True|try|typedef|"
    r"unsigned|var|void|while|with|yield)\b)"
    r"|(?P<call>\b[A-Za-z_]\w*(?=\s*\())"
)


def _syntax_ranges(box, numbers):
    """Yield work units per token and per line, including empty lines.

    Read one line at a time so large pastes do not copy the whole document.
    """
    last = int(box.index("end-1c").split(".")[0])
    for number in range(1, last + 1):
        line = box.get(f"{number}.0", f"{number}.end")
        if numbers and number <= len(numbers) and numbers[number - 1] is None:
            yield "note", f"{number}.0", f"{number + 1}.0"
            indent = len(line) - len(line.lstrip())
            yield "explanation", f"{number}.{indent}", f"{number}.end"
        else:
            for match in TOKEN.finditer(line):
                yield match.lastgroup, f"{number}.{match.start()}", f"{number}.{match.end()}"
        yield None


class CodeEditorPane:
    """Own both text widgets and cancel stale highlighting when a document changes."""

    def __init__(self, window: CodeReaderWindow):
        self.window = window
        self.controller = window.controller
        self.root = window.root
        root = window.shell
        self.viewing = self.peek = self.demo = False
        self.result = None
        self.row_map = []
        self.color_job = None
        self._jobs = {}
        self._redraw = None
        colors = (
            ["#db9bea", "#ebca86", "#e3b9ff", "#80d6f9", "#9db1bc"]
            if self.window.dark
            else ["#8436c6", "#a35515", "#c03d61", "#104fcf", "#5f785b"]
        )
        style = ttk.Style(root)
        style.theme_use("clam")
        for direction in ("Vertical", "Horizontal"):
            name = direction + ".TScrollbar"
            style.layout(
                name,
                [
                    (
                        direction + ".Scrollbar.trough",
                        {
                            "sticky": "nswe",
                            "children": [
                                (direction + ".Scrollbar.thumb", {"expand": 1, "sticky": "nswe"})
                            ],
                        },
                    )
                ],
            )
            style.configure(
                name,
                background=self.window.tile,
                troughcolor=self.window.paper,
                bordercolor=self.window.paper,
                lightcolor=self.window.tile,
                darkcolor=self.window.tile,
                arrowsize=9,
                width=9,
            )
            style.map(name, background=[("active", self.window.hover)])
        self.panel = surface(
            root,
            self.window.paper,
            radius=17 if not self.window.dark else 11,
            border=self.window.frost,
            fill="both",
            expand=True,
            padx=20,
        )
        self.frame = tk.Frame(self.panel, bg=self.window.paper)
        self.frame.pack(fill="both", expand=True, padx=8, pady=(6, 6))
        self.frame.columnconfigure(1, weight=1)
        self.frame.rowconfigure(0, weight=1)
        self.gutter = tk.Canvas(self.frame, width=49, bg=self.window.paper, highlightthickness=0)
        self.gutter.grid(row=0, column=0, sticky="ns")
        self.ybar = ttk.Scrollbar(self.frame, orient="vertical")
        self.ybar.grid(row=0, column=2, sticky="ns")
        self.xbar = ttk.Scrollbar(self.frame, orient="horizontal")
        self.xbar.grid(row=1, column=1, sticky="ew")
        self.source, self.output = [
            tk.Text(
                self.frame,
                bg=self.window.paper,
                fg=self.window.ink,
                selectbackground=self.window.active,
                selectforeground=self.window.on_primary,
                insertbackground=self.window.accent,
                padx=17,
                pady=4,
                bd=0,
                highlightthickness=0,
                font=("Consolas", -18),
                tabs=("40",),
                spacing1=4,
                spacing3=4,
                width=1,
                height=1,
                wrap="none",
                undo=editable,
                maxundo=60,
                cursor="xterm",
            )
            for editable in (True, False)
        ]
        for box in (self.source, self.output):
            for token, color in zip(("keyword", "string", "number", "call", "comment"), colors):
                box.tag_configure(token, foreground=color)
            box.tag_configure("note", foreground=self.window.note, wrap="char")
            box.tag_configure("explanation", font=("Microsoft YaHei UI", -16))
            box.tag_raise("sel")
            box.bind("<Configure>", lambda e: self.draw_numbers())
            box.bind("<Control-a>", self.select_all)
        self.source.bind("<<Modified>>", self.modified)
        self.output.bind("<KeyPress-space>", lambda e: self.peek_source(True))
        self.output.bind("<KeyRelease-space>", lambda e: self.peek_source(False))
        self.output.bind("<FocusOut>", lambda e: self.peek_source(False))
        self.output.bind("<<Paste>>", self.paste)
        self.output.bind("<Double-Button-1>", self.copy_text)

    def dispose(self) -> None:
        if self.color_job:
            self.root.after_cancel(self.color_job)
        if self._redraw:
            self.root.after_cancel(self._redraw)
        for job in self._jobs.values():
            self.root.after_cancel(job)
        self._jobs.clear()

    def queue_numbers(self) -> None:
        if self._redraw is None:
            self._redraw = self.root.after_idle(self._redraw_numbers)

    def _redraw_numbers(self):
        self._redraw = None
        self.draw_numbers()

    @property
    def box(self) -> tk.Text:
        return self.output if self.viewing else self.source

    def text(self) -> str:
        return self.source.get("1.0", "end-1c")

    def select_all(self, e):
        e.widget.tag_add("sel", "1.0", "end-1c")
        return "break"

    def draw_numbers(self, *args) -> None:
        if args:
            self.ybar.set(*args)
            self.visibility(self.ybar, *args)
        box = self.box
        self.gutter.delete("all")
        self.gutter.create_line(48, 0, 48, self.gutter.winfo_height(), fill=self.window.line)
        n = int(box.index("@0,0").split(".")[0])
        last = int(box.index("end-1c").split(".")[0])
        while n <= last and (info := box.dlineinfo(f"{n}.0")) is not None:
            value = self.row_map[n - 1] if self.viewing and n <= len(self.row_map) else n
            if value:
                self.gutter.create_text(
                    32,
                    info[1] + info[3] // 2,
                    text=str(value),
                    anchor="e",
                    fill=self.window.mute,
                    font=("Consolas", -15),
                )
            n += 1

    @staticmethod
    def visibility(bar, low, high):
        needed = float(low) > 0 or float(high) < 0.99999
        if needed and not bar.winfo_manager():
            bar.grid()
        elif not needed and bar.winfo_manager():
            bar.grid_remove()

    def scroll_x(self, low, high):
        self.xbar.set(low, high)
        self.visibility(self.xbar, low, high)

    def _cancel_highlight(self, box):
        pending = self._jobs.pop(box, None)
        if pending:
            self.root.after_cancel(pending)

    def highlight(self, box: tk.Text) -> None:
        """Batch Tcl calls and yield to Tk between chunks for both views."""
        self._cancel_highlight(box)
        for name in (*TOKEN.groupindex, "note", "explanation"):
            box.tag_remove(name, "1.0", "end")
        ranges = _syntax_ranges(box, self.row_map if box is self.output else None)

        def batch():
            self._jobs.pop(box, None)
            grouped = {}
            exhausted = False
            for _ in range(240):
                try:
                    unit = next(ranges)
                except StopIteration:
                    exhausted = True
                    break
                if unit:
                    name, start, end = unit
                    grouped.setdefault(name, []).extend((start, end))
            for name, spans in grouped.items():
                box.tag_add(name, *spans)
            if not exhausted:
                self._jobs[box] = self.root.after(1, batch)

        batch()

    def modified(self, event=None):
        if not self.source.edit_modified():
            return
        self.source.edit_modified(False)
        self._cancel_highlight(self.source)
        self.controller.frame_id = None
        self.result = None
        self.demo = False
        self.window.annotated.configure(state="disabled")
        self.window.meta.configure(text=f"{self.source.index('end-1c').split('.')[0]} 行")
        if self.color_job:
            self.root.after_cancel(self.color_job)
        self.color_job = self.root.after(140, self.recolor)
        self.draw_numbers()

    def recolor(self):
        self.color_job = None
        self.highlight(self.source)

    def replace(self, code: str, capture=None) -> None:
        if self.color_job:
            self.root.after_cancel(self.color_job)
            self.color_job = None
        self._cancel_highlight(self.output)
        self.controller.frame_id = None
        self.controller.capture_info = capture
        self.result = None
        self.demo = False
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.configure(state="disabled")
        self.window.summary.configure(text="")
        self.source.delete("1.0", "end")
        self.source.insert("1.0", code.replace("\r\n", "\n").replace("\r", "\n"))
        self.source.mark_set("insert", "1.0")
        self.source.edit_reset()
        self.source.edit_modified(False)
        self.highlight(self.source)
        self.view(False)

    def clear(self):
        if not self.controller.job:
            self.controller.notes_cache.clear()
            self.replace("")

    def paste(self, event=None) -> str:
        if not self.controller.job:
            try:
                code = self.root.clipboard_get()
                if not code.strip() or "\0" in code:
                    raise ValueError
                if len(code) > 12000:
                    self.window.status.configure(
                        text="内容过长，请分段粘贴，每次不超过 12000 字符。"
                    )
                else:
                    self.replace(code)
            except (tk.TclError, ValueError):
                self.window.status.configure(text="剪贴板没有可用的代码文本。")
        return "break"

    def copy_text(self, event=None) -> str:
        with_notes = self.viewing and not self.peek
        text = self.output.get("1.0", "end-1c") if with_notes else self.text()
        if text:
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(text)
                self.window.status.configure(
                    text="已复制带注释的文本。" if with_notes else "已复制原码。"
                )
            except tk.TclError:
                self.window.status.configure(text="剪贴板正忙，请重试。")
        return "break"

    def finish(self, result: dict, demo: bool = False) -> None:
        self.result, self.demo = result, demo
        content, self.row_map = annotate(self.text(), result)
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("1.0", content)
        self.highlight(self.output)
        self.output.configure(state="disabled")
        self.output.yview_moveto(0)
        self.output.xview_moveto(0)
        self.view(True)

    def view(self, use_notes: bool) -> None:
        if use_notes and not self.result:
            return
        self.peek_source(False)
        self.viewing = use_notes
        for box in (self.source, self.output):
            box.configure(yscrollcommand="", xscrollcommand="")
            box.grid_forget()
        self.box.grid(row=0, column=1, sticky="nsew")
        self.ybar.configure(command=self.box.yview)
        self.xbar.configure(command=self.box.xview)
        self.box.configure(yscrollcommand=self.draw_numbers, xscrollcommand=self.scroll_x)
        self.window.original.configure(
            bg=self.window.tile if use_notes else self.window.active,
            hover=self.window.hover if use_notes else self.window.pressed,
            fg=self.window.ink if use_notes else self.window.on_primary,
        )
        self.window.annotated.configure(
            bg=self.window.active if use_notes else self.window.tile,
            hover=self.window.pressed if use_notes else self.window.hover,
            fg=self.window.on_primary if use_notes else self.window.ink,
            state="normal" if self.result else "disabled",
        )
        if use_notes:
            if (
                self.controller.capture_info
                and len(self.text().split("\n")) == self.controller.capture_info[3]
            ):
                self.window.project.pack(side="right", padx=4, before=self.window.action)
            else:
                self.window.project.pack_forget()
            self.window.summary.configure(text=self.result["summary"])
            self.window.summary_icon.configure(text="✦")
            prefix = (
                "示例  ·  " if self.demo else "本地提示  ·  " if self.result.get("local") else ""
            )
            self.window.meta.configure(
                text=prefix
                + self.result["language"]
                + "   ·   "
                + str(len(self.result["comments"]))
                + " 条注释"
            )
            self.window.status.configure(text="按住空格看源码，双击复制全文。")
            if self.controller.capture_info:
                self.window.status.configure(text="点选区旁的「展开」查看全文，Alt + C 收起。")
            if comment_format(self.result["language"])[0] == "▸ ":
                self.window.status.configure(text="此格式仅供阅读，▸ 标记的解释不属于源码。")
            self.window.action.configure(
                text="编辑源码",
                icon="back",
                bg=self.window.paper,
                fg=self.window.accent,
                hover=self.window.hover,
            )
            self.window.copy.configure(text="复制解读")
        else:
            self.window.project.pack_forget()
            self.window.summary.configure(
                text=f"点击「生成注释」会将下方代码发送给 {self.controller.provider()}，请先移除敏感信息。"
            )
            self.window.summary_icon.configure(text="ⓘ")
            self.window.meta.configure(text=f"{self.source.index('end-1c').split('.')[0]} 行")
            self.window.status.configure(
                text=f"{self.window.model_name}  ·  思考强度 {LEVELS[self.window.effort]}"
            )
            self.window.action.configure(
                text="生成注释",
                icon="spark",
                bg=self.window.primary,
                fg=self.window.on_primary,
                hover=self.window.pressed,
            )
            self.window.copy.configure(text="复制源码")
        self.box.focus_set()
        self.queue_numbers()

    def peek_source(self, on):
        if self.viewing and self.peek != on:
            self.peek = on
            self.output.tag_configure("note", elide=on)
            self.queue_numbers()
        return "break"
