"""Editable source, read-only annotations, syntax tags and linked line numbers."""

from __future__ import annotations

import re
import tkinter as tk
from collections.abc import Iterator
from tkinter import ttk
from typing import TYPE_CHECKING

from crow_overlay_app.code_reader.annotations import (
    Explanation,
    annotate,
    comment_format,
)
from crow_overlay_app.config.language import effort_title, model_title, ui
from crow_overlay_app.ui.core.controls import retint, surface
from crow_overlay_app.ui.core.theme import CODE_FAMILY, SYMBOL_FAMILY, tk_font

if TYPE_CHECKING:
    from crow_overlay_app.code_reader.controller import CaptureInfo
    from crow_overlay_app.ui.reader.window import CodeReaderWindow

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


def _syntax_ranges(
    box: tk.Text, numbers: list[int | None] | None
) -> Iterator[tuple[str, str, str] | None]:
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

    def __init__(self, window: CodeReaderWindow) -> None:
        self.window = window
        self.controller = window.controller
        self.root = window.root
        root = window.shell
        self.viewing = self.peek = self.demo = False
        self.result = None
        self.row_map = []
        self._number_key = None
        self.color_job = None
        self._jobs = {}
        self._redraw = None
        t = window.t
        space = t.space
        size = window.size
        self._style = style = ttk.Style(root)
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
        self.panel = surface(
            root,
            t.paper,
            radius=t.radius.panel,
            specular=t.specular,
            fill="both",
            expand=True,
            padx=size(space.lg),
        )
        self.frame = tk.Frame(self.panel, bg=t.paper)
        self.frame.pack(fill="both", expand=True, padx=size(space.sm), pady=size(space.sm))
        self.frame.columnconfigure(1, weight=1)
        self.frame.rowconfigure(0, weight=1)
        self.gutter = tk.Canvas(self.frame, width=size(46), bg=t.paper, highlightthickness=0)
        self.gutter.grid(row=0, column=0, sticky="ns")
        self.ybar = ttk.Scrollbar(self.frame, orient="vertical")
        self.ybar.grid(row=0, column=2, sticky="ns")
        self.xbar = ttk.Scrollbar(self.frame, orient="horizontal")
        self.xbar.grid(row=1, column=1, sticky="ew")
        self.source, self.output = [
            tk.Text(
                self.frame,
                padx=size(space.md),
                pady=size(space.xs),
                bd=0,
                highlightthickness=0,
                font=tk_font(t.type.code, scale=window.scale, family=CODE_FAMILY),
                tabs=(size(40),),
                spacing1=size(space.xs),
                spacing3=size(space.xs),
                width=1,
                height=1,
                wrap="none",
                undo=editable,
                maxundo=60,
                cursor="xterm",
            )
            for editable in (True, False)
        ]
        self.retint()
        for box in (self.source, self.output):
            box.bind("<Configure>", lambda e: self.draw_numbers())
            box.bind("<Control-a>", self.select_all)
        self.source.bind("<<Modified>>", self.modified)
        self.output.bind("<KeyPress-space>", lambda e: self.peek_source(True))
        self.output.bind("<KeyRelease-space>", lambda e: self.peek_source(False))
        self.output.bind("<FocusOut>", lambda e: self.peek_source(False))
        self.output.bind("<<Paste>>", self.paste)
        self.output.bind("<Double-Button-1>", self.copy_text)

    def retint(self) -> None:
        """Repaint existing documents and syntax tags without changing the text."""
        t, size = self.window.t, self.window.size
        retint(self.panel, t.paper, specular=t.specular)
        self.frame.configure(bg=t.paper)
        self.gutter.configure(bg=t.paper)
        for direction in ("Vertical", "Horizontal"):
            name = direction + ".TScrollbar"
            self._style.configure(
                name,
                background=t.tile,
                troughcolor=t.paper,
                bordercolor=t.paper,
                lightcolor=t.tile,
                darkcolor=t.tile,
                arrowsize=size(t.space.sm),
                width=size(t.space.sm),
            )
            self._style.map(name, background=[("active", t.hover)])
        for box in (self.source, self.output):
            box.configure(
                bg=t.paper,
                fg=t.ink,
                selectbackground=t.active,
                selectforeground=t.on_primary,
                insertbackground=t.accent,
            )
            for token, color in zip(("keyword", "string", "number", "call", "comment"), t.syntax):
                box.tag_configure(token, foreground=color)
            box.tag_configure(
                "note",
                foreground=t.note,
                background=t.note_bg,
                wrap="char",
                lmargin1=size(t.space.sm),
                lmargin2=size(t.space.lg),
                rmargin=size(t.space.sm),
                spacing1=size(t.space.xs),
                spacing3=size(t.space.xs),
            )
            box.tag_configure("explanation", font=tk_font(t.type.summary, scale=self.window.scale))
            box.tag_raise("sel")
        self.queue_numbers()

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

    def _redraw_numbers(self) -> None:
        self._redraw = None
        self.draw_numbers()

    @property
    def box(self) -> tk.Text:
        return self.output if self.viewing else self.source

    def text(self) -> str:
        return self.source.get("1.0", "end-1c")

    def select_all(self, event: tk.Event) -> str:
        event.widget.tag_add("sel", "1.0", "end-1c")
        return "break"

    def draw_numbers(self, *args) -> None:
        """Keep the scrollbar current but repaint only a changed gutter."""
        if args:
            self.ybar.set(*args)
            self.visibility(self.ybar, *args)
        box = self.box
        size, t = self.window.size, self.window.t
        height = box.winfo_height()
        first_index = box.index("@0,0")
        last_index = box.index(f"@0,{height - 1}")
        line_number = int(first_index.split(".")[0])
        last = int(last_index.split(".")[0])
        info = box.dlineinfo(first_index)
        bottom = box.dlineinfo(last_index)
        # Compare pixel offsets as a partial-line scroll can keep both row numbers.
        key = (
            box,
            self.viewing,
            self.peek,
            t,
            self.window.scale,
            box.winfo_width(),
            height,
            line_number,
            last,
            info and (info[1], info[3]),
            bottom and (bottom[1], bottom[3]),
            tuple(self.row_map[line_number - 1 : last]) if self.viewing else (),
        )
        if self._number_key == key:
            return
        self._number_key = key
        self.gutter.delete("all")
        while line_number <= last and info is not None:
            value = (
                self.row_map[line_number - 1]
                if self.viewing and line_number <= len(self.row_map)
                else line_number
            )
            center = info[1] + info[3] // 2
            if value:
                self.gutter.create_text(
                    size(34),
                    center,
                    text=str(value),
                    anchor="e",
                    fill=t.mute,
                    font=tk_font(t.type.input, scale=self.window.scale, family=CODE_FAMILY),
                )
            elif not self.peek and info[3] > 0:
                x, radius = size(27), size(t.space.md)
                self.gutter.create_oval(
                    x - radius,
                    center - radius,
                    x + radius,
                    center + radius,
                    fill=t.note_bg,
                    outline="",
                )
                self.gutter.create_text(
                    x,
                    center,
                    text="✦",
                    fill=t.note,
                    font=tk_font(t.type.small, scale=self.window.scale, family=SYMBOL_FAMILY),
                )
            line_number += 1
            if line_number <= last:
                info = box.dlineinfo(f"{line_number}.0")

    @staticmethod
    def visibility(bar: ttk.Scrollbar, low: str, high: str) -> None:
        needed = float(low) > 0 or float(high) < 0.99999
        if needed and not bar.winfo_manager():
            bar.grid()
        elif not needed and bar.winfo_manager():
            bar.grid_remove()

    def scroll_x(self, low: str, high: str) -> None:
        self.xbar.set(low, high)
        self.visibility(self.xbar, low, high)

    def _cancel_highlight(self, box):
        pending = self._jobs.pop(box, None)
        if pending:
            self.root.after_cancel(pending)

    def highlight(self, box: tk.Text) -> None:
        """Batch Tcl calls and yield to Tk between chunks for both views."""
        self._cancel_highlight(box)
        if box is self.output:
            self._number_key = None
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
            if "note" in grouped and self.viewing:
                # Wrapping a note can shift interior rows without moving either edge.
                self._number_key = None
                self.queue_numbers()
            if not exhausted:
                self._jobs[box] = self.root.after(1, batch)

        batch()

    def modified(self, event: tk.Event | None = None) -> None:
        if not self.source.edit_modified():
            return
        self.source.edit_modified(False)
        self._cancel_highlight(self.source)
        self.controller.frame_id = None
        self.result = None
        self.demo = False
        self.window.meta.configure(text=ui("{0} 行", self.source.index("end-1c").split(".")[0]))
        if self.color_job:
            self.root.after_cancel(self.color_job)
        self.color_job = self.root.after(140, self.recolor)
        self.draw_numbers()

    def recolor(self) -> None:
        self.color_job = None
        self.highlight(self.source)

    def replace(self, code: str, capture: CaptureInfo | None = None) -> None:
        """Install new source text and discard results tied to the old document."""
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

    def clear(self) -> None:
        if not self.controller.job:
            self.controller.notes_cache.clear()
            self.replace("")

    def paste(self, event: tk.Event | None = None) -> str:
        if not self.controller.job:
            try:
                code = self.root.clipboard_get()
                if not code.strip() or "\0" in code:
                    raise ValueError
                if len(code) > 12000:
                    self.window.status.configure(
                        text=ui("内容过长，请分段粘贴，每次不超过 12000 字符。")
                    )
                else:
                    self.replace(code)
            except (tk.TclError, ValueError):
                self.window.status.configure(text=ui("剪贴板没有可用的代码文本。"))
        return "break"

    def copy_text(self, event: tk.Event | None = None) -> str:
        with_notes = self.viewing and not self.peek
        text = self.output.get("1.0", "end-1c") if with_notes else self.text()
        if text:
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(text)
                self.window.status.configure(
                    text=ui("已复制带注释的文本。") if with_notes else ui("已复制原码。")
                )
            except tk.TclError:
                self.window.status.configure(text=ui("剪贴板正忙，请重试。"))
        return "break"

    def finish(self, result: Explanation, demo: bool = False) -> None:
        """Render a read-only annotated view while preserving the editable source."""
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
        self.window.tabs.current(int(use_notes))
        if use_notes:
            if (
                self.controller.capture_info
                and len(self.text().split("\n")) == self.controller.capture_info[3]
            ):
                self.window.project.pack(
                    side="right",
                    padx=self.window.size(self.window.t.space.xs),
                    before=self.window.action,
                )
            else:
                self.window.project.pack_forget()
            self.window.summary.configure(text=self.result["summary"])
            self.window.summary_icon.configure(text="✦")
            prefix = (
                ui("示例  ·  ")
                if self.demo
                else ui("本地提示  ·  ")
                if self.result.get("local")
                else ""
            )
            self.window.meta.configure(
                text=prefix
                + self.result["language"]
                + "   ·   "
                + str(len(self.result["comments"]))
                + ui(" 条注释")
            )
            self.window.status.configure(text=ui("按住空格看源码，双击复制全文。"))
            if self.controller.capture_info:
                self.window.status.configure(text=ui("点选区旁的「展开」查看全文，Alt + C 收起。"))
            if comment_format(self.result["language"])[0] == "▸ ":
                self.window.status.configure(text=ui("此格式仅供阅读，▸ 标记的解释不属于源码。"))
            self.window.action.configure(
                text=ui("编辑源码"),
                icon="back",
                bg=self.window.paper,
                fg=self.window.accent,
                hover=self.window.hover,
            )
        else:
            self.window.project.pack_forget()
            self.window.summary.configure(
                text=ui(
                    "点击「生成注释」会将下方代码发送给 {0}，请先移除敏感信息。",
                    ui(self.controller.provider()),
                )
            )
            self.window.summary_icon.configure(text="ⓘ")
            self.window.meta.configure(text=ui("{0} 行", self.source.index("end-1c").split(".")[0]))
            self.window.status.configure(
                text=ui(
                    "{0}  ·  思考强度 {1}",
                    model_title(self.window.model_name),
                    effort_title(self.window.effort),
                )
            )
            self.window.action.configure(
                text=ui("生成注释"),
                icon="spark",
                bg=self.window.primary,
                fg=self.window.on_primary,
                hover=self.window.t.pressed,
            )
        self.box.focus_set()
        self.queue_numbers()

    def peek_source(self, on: bool) -> str:
        if self.viewing and self.peek != on:
            self.peek = on
            self.output.tag_configure("note", elide=on)
            self.queue_numbers()
        return "break"
