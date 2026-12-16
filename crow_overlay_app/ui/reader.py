from crow_overlay_app.paths import ICON
"""Optional Windows code reader. Run independently of the translation hotkeys."""
import ctypes as ct
import sys
import hashlib
from ctypes import wintypes as wt
import queue
from pathlib import Path
from urllib.parse import urlsplit
import re
import threading
import time
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk
from crow_overlay_app.platform import shortcut as crow_shortcut
from crow_overlay_app.ui.menu import Menu
from crow_overlay_app.ui.controls import Button, Opacity, surface, titlebar

from crow_overlay_app.code_reader.engine import explain
from crow_overlay_app.code_reader.quick import preview as quick_preview
from crow_overlay_app.ui import models as crow_models
from crow_overlay_app.ui.inline import Inline, grab_region
from crow_overlay_app.ui.hud import Companion
from crow_overlay_app.ui.theme import THEMES, theme_name, save_theme, palette

U = ct.windll.user32
K = ct.windll.kernel32
K.CreateEventW.restype = wt.HANDLE
U.GetParent.restype = wt.HWND

SAMPLE = """static int read_sensor(int *value) {
    if (value == NULL)
        return -EINVAL;

    int ret = sensor_read(value);
    if (ret < 0)
        return ret;
    return 0;
}"""
DEMO = dict(language="C", summary="读取传感器数据，结果通过指针写回。返回值用来报告成功或失败。",
            comments={2: "先检查输出指针，避免把空指针传给底层驱动。",
                      5: "底层接口把读数写入 *value，返回的状态码保存在 ret 中。",
                      6: "原样返回负数错误码，方便调用方区分失败原因。"})

# A lightweight highlighter. Never evaluate code or use generated code as source.
TOKEN = re.compile(r"""(?P<string>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')"""
                   r"|(?P<comment>//[^\n]*|#[ \t][^\n]*)"
                   r"|(?P<number>\b(?:0x[\da-fA-F]+|\d+(?:\.\d+)?)\b)"
                   r"|(?P<keyword>\b(?:auto|bool|break|case|char|class|const|continue|def|do|"
                   r"double|elif|else|enum|except|export|false|False|float|for|from|fn|func|"
                   r"function|if|import|in|int|interface|let|long|new|None|null|NULL|private|"
                   r"public|return|self|size_t|static|struct|switch|true|True|try|typedef|"
                   r"unsigned|var|void|while|with|yield)\b)"
                   r"|(?P<call>\b[A-Za-z_]\w*(?=\s*\())")


def comment_format(language):
    lang = language.lower().strip()
    if lang in ("c", "c++", "c/c++", "cpp", "c#", "java", "javascript", "typescript",
                "go", "golang", "rust", "kotlin", "swift", "php", "dart", "jsx", "tsx",
                "verilog", "systemverilog", "scala", "objective-c", "js", "ts"):
        return "// ", ""
    if lang in ("python", "python 3", "shell", "sh", "bash", "zsh", "powershell",
                "perl", "r", "ruby", "yaml", "toml", "makefile", "dockerfile"):
        return "# ", ""
    if lang in ("sql", "lua", "haskell", "vhdl"):
        return "-- ", ""
    if lang in ("css", "scss"):
        return "/* ", " */"
    if lang in ("html", "xml"):
        return "<!-- ", " -->"
    return "▸ ", ""  # display-only notes for formats such as JSON


def annotate(source, result):
    """Build a view and map visible rows back to source rows. None denotes a note."""
    start, end = comment_format(result["language"])
    rows, numbers = [], []
    for i, line in enumerate(source.split("\n"), 1):
        note = result["comments"].get(i)
        if note:
            indent = line[:len(line) - len(line.lstrip(" \t"))]
            if end:
                note = note.replace("*/", "* /").replace("--", "—")
            if note.endswith("\\"):
                note += "。"
            rows.append(indent + start + note + end)
            numbers.append(None)
        rows.append(line)
        numbers.append(i)
    return "\n".join(rows), numbers


class Reader:
    def __init__(self, root, event=None, capture_event=None):
        self.root, self.event = root, event
        self.theme_menu = Menu(root)
        self.capture_event = capture_event
        self.inline = Inline(root)
        self.inline.on_change = self.detach_hud
        self.companion = Companion(self)
        self.hud_area = self.hud_result = None
        self.hud_pending = False
        self.hud_enabled = False
        self.capture_info = None
        self.frame_id = None
        self.quick_result = None
        self.service = crow_models.load_profile()
        self.model_name, self.effort = crow_models.speed(crow_models.identify(self.service), self.service)
        self.notes_cache = {}
        self.settings = None
        self.events = queue.Queue()
        self.job = self.selection = self.result = None
        self.capture_timer = None
        self.picker_escape = None
        self.capture_ticket = self.last_request = None
        self.shortcut_since = time.monotonic()
        self.last_key = None
        self.hotkey = crow_shortcut.Shortcut(lambda ticket: self.events.put(("capture", ticket)))
        self.peek = self.demo = self.viewing = False
        self.color_job = None
        self.row_map = []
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
        self.replace(SAMPLE)
        self.finish(DEMO, demo=True)
        self.hotkey.start()
        self.sync_key()
        root.after(10, self.poll)

    def appearance_menu(self):
        rows = [dict(kind="radio", label=n, selected=n==self.theme,
                     command=lambda n=n: self.switch_theme(n, save=True)) for n in THEMES]
        button = self.theme_button
        self.theme_menu.open(rows, self.theme, button.winfo_rootx(),
                             button.winfo_rooty()+button.winfo_height()+5)

    def switch_theme(self, name, save=False):
        if (name == self.theme or self.settings or self.selection or self.job
                or self.hud_pending or self.capture_timer or self.companion.win):
            return
        if save:
            try:
                save_theme(name)
            except OSError:
                self.status.configure(text="无法保存外观设置。")
                return
        source, result, demo = self.text(), self.result, self.demo
        capture, viewing = self.capture_info, self.viewing
        caret = self.source.index("insert")
        offset = self.box.yview()[0]
        if self.color_job:
            self.root.after_cancel(self.color_job)
            self.color_job = None
        for child in self.root.winfo_children():
            if isinstance(child, tk.Frame):
                child.destroy()
        self.theme = name
        self.peek = self.viewing = False
        self.build_reader()
        self.replace(source, capture)
        if result:
            self.finish(result, demo=demo)
            if not viewing:
                self.view(False)
        self.source.mark_set("insert", caret)
        self.box.yview_moveto(offset)
        self.sync_key(force=True)

    def build_reader(self):
        root = self.root
        icon = ICON
        self.dark, soft = self.theme == THEMES[1], self.theme == THEMES[2]
        for attr, color in palette(self.theme).items():
            setattr(self, attr, color)
        self.pressed = ("#1050c8", "#89efb7", "#0f5437")[THEMES.index(self.theme)]
        self.frost = ("#ffffff", self.line, "#f7ebdb")[THEMES.index(self.theme)]
        colors = (["#db9bea", "#ebca86", "#e3b9ff", "#80d6f9", "#9db1bc"] if self.dark
                  else ["#8436c6", "#a35515", "#c03d61", "#104fcf", "#5f785b"])
        root.configure(bg=self.bg)
        style = ttk.Style(root)
        style.theme_use("clam")
        for direction in ("Vertical", "Horizontal"):
            name = direction+".TScrollbar"
            style.layout(name, [(direction+".Scrollbar.trough",
                          {"sticky": "nswe", "children": [(direction+".Scrollbar.thumb",
                           {"expand": 1, "sticky": "nswe"})]})])
            style.configure(name, background=self.tile, troughcolor=self.paper, bordercolor=self.paper,
                            lightcolor=self.tile, darkcolor=self.tile, arrowsize=9, width=9)
            style.map(name, background=[("active", self.hover)])
        header = tk.Frame(root, bg=self.bg)
        header.pack(fill="x", padx=22, pady=(15, 13))
        if icon.exists():
            self.mark = ImageTk.PhotoImage(Image.open(icon).resize((32, 32), Image.Resampling.LANCZOS))
            tk.Label(header, image=self.mark, bg=self.bg, bd=0).pack(side="left", padx=(0, 10))
        self.label(header, "代码解读", self.ink, 21, True).pack(side="left")
        self.theme_button = self.button(header, self.theme, self.appearance_menu, icon="appearance", pad=11)
        self.theme_button.pack_configure(padx=(15, 0))
        self.theme_button.configure(fg=self.accent, bg=self.paper)
        self.model_btn = self.button(header, "模型设置", self.configure_service, "right", icon="tune", plain=True)
        self.model_btn.configure(fg=self.ink)
        tk.Frame(header, width=1, height=19, bg=self.line).pack(side="right", padx=9)
        self.hud_button = self.button(header, "原位提示", self.toggle_hud, "right", plain=True, pad=10)
        self.sync_hud()
        self.key_btn = self.button(header, "Alt + C", self.toggle_key, "right", plain=True, pad=9, min_width=111)
        self.key_btn.configure(switch=False)
        tk.Frame(root, height=1, bg=self.frost).pack(fill="x")
        self.footer = tk.Frame(root, bg=self.bg)
        self.footer.pack(side="bottom", fill="x", padx=22, pady=(15, 17))
        self.action = self.button(self.footer, "生成注释", self.generate, "right", icon="spark", min_width=118)
        self.project = self.button(self.footer, "贴回行尾", self.project_notes, "right", icon="crop", primary=True)
        self.project.pack_forget()
        self.opacity_label = self.label(self.footer, "", self.ink, 14)
        self.opacity_label.pack(side="left", padx=(0, 8))
        self.opacity_scale = Opacity(self.footer, self.alpha, self.opacity, self.primary, self.line)
        self.opacity_scale.pack(side="left", padx=(0, 15))
        tk.Frame(self.footer, width=1, height=16, bg=self.line).pack(side="left", padx=(0, 15))
        self.status = self.label(self.footer, "", self.mute, 13)
        self.status.configure(justify="left", anchor="w", wraplength=355)
        self.status.pack(fill="x", expand=True, side="left")
        self.status.bind("<Configure>", lambda e: self.status.configure(wraplength=max(135, e.width-6)))
        bar = tk.Frame(root, bg=self.bg)
        bar.pack(fill="x", padx=21, pady=(14, 12))
        tabs = surface(bar, self.tile, radius=17 if soft else 11, side="left")
        self.original = self.button(tabs, "源代码", lambda: self.view(False), tab=True, min_width=99)
        self.annotated = self.button(tabs, "中文注释", lambda: self.view(True), tab=True, min_width=103)
        self.copy = self.button(bar, "复制", self.copy_text, "right", icon="copy", plain=True, pad=10)
        self.clear_button = self.button(bar, "清空", self.clear, "right", icon="clear", plain=True, pad=10)
        tk.Frame(bar, width=1, height=18, bg=self.line).pack(side="right", padx=7)
        self.paste_button = self.button(bar, "粘贴", self.paste, "right", icon="paste", plain=True, pad=11)
        self.capture_button = self.button(bar, "框选代码", self.capture, "right", icon="crop", plain=True, pad=10)
        for button in (self.paste_button, self.capture_button, self.copy):
            button.configure(fg=self.ink)
        self.meta = self.label(bar, "", self.mute, 13)
        self.meta.pack(side="left", padx=13)
        self.notice = surface(root, self.hint, radius=16 if soft else 12, border=self.frost,
                              fill="x", padx=20, pady=(0, 12))
        self.summary_icon = self.label(self.notice, "✦", "#feb125" if soft else "#9465f7" if not self.dark else self.accent, 23)
        self.summary_icon.pack(side="left", padx=(12, 8))
        self.summary = self.label(self.notice, "", self.ink, 16)
        self.summary.configure(justify="left", anchor="w", wraplength=680, pady=9)
        self.summary.pack(side="left", fill="x", expand=True, padx=(2, 10))
        self.summary.bind("<Configure>", lambda e: self.summary.configure(wraplength=max(200, e.width-6)))
        self.panel = surface(root, self.paper, radius=17 if not self.dark else 11, border=self.frost,
                             fill="both", expand=True, padx=20)
        self.editor = tk.Frame(self.panel, bg=self.paper)
        self.editor.pack(fill="both", expand=True, padx=8, pady=(6, 6))
        self.editor.columnconfigure(1, weight=1)
        self.editor.rowconfigure(0, weight=1)
        self.gutter = tk.Canvas(self.editor, width=49, bg=self.paper, highlightthickness=0)
        self.gutter.grid(row=0, column=0, sticky="ns")
        self.ybar = ttk.Scrollbar(self.editor, orient="vertical")
        self.ybar.grid(row=0, column=2, sticky="ns")
        self.xbar = ttk.Scrollbar(self.editor, orient="horizontal")
        self.xbar.grid(row=1, column=1, sticky="ew")
        self.source, self.output = [
            tk.Text(self.editor, bg=self.paper, fg=self.ink, selectbackground=self.active,
                    selectforeground=self.on_primary, insertbackground=self.accent, padx=17, pady=4,
                    bd=0, highlightthickness=0, font=("Consolas", -18), tabs=("40",),
                    spacing1=4, spacing3=4, width=1, height=1, wrap="none",
                    undo=editable, maxundo=60, cursor="xterm")
            for editable in (True, False)]
        for box in (self.source, self.output):
            for token, color in zip(("keyword", "string", "number", "call", "comment"), colors):
                box.tag_configure(token, foreground=color)
            box.tag_configure("note", foreground=self.note, wrap="char")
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
        titlebar(root, self.dark, self.bg)

    def configure_service(self):
        if self.settings:
            self.show()
        elif not self.job:
            crow_models.Settings(self)

    def provider(self):
        name = crow_models.identify(self.service)
        if name == crow_models.CUSTOM:
            return urlsplit(self.service[0]).hostname
        return name

    def sync_hud(self):
        self.hud_enabled = crow_models.hud_enabled(self.service, self.model_name)
        self.hud_button.configure(switch=self.hud_enabled,
                                  fg=self.ink if self.hud_enabled else self.mute)

    def toggle_hud(self):
        if self.job:
            return
        if not self.hud_enabled:
            from tkinter import messagebox
            if not messagebox.askyesno("启用原位提示",
                f"按 Alt + C 框选并松手，识别出的代码文字将直接发送给 {self.provider()} "
                f"（{self.model_name}）。\n\n截图仅在本机处理。请避开密钥和敏感内容。"
                "\n需要先校对时，可点窗口里的「框选代码」。", parent=self.root):
                return
        try:
            crow_models.set_hud(self.service, self.model_name, not self.hud_enabled)
        except OSError:
            self.status.configure(text="无法保存原位提示偏好。")
            return
        self.sync_hud()
        self.status.configure(text="Alt + C 松手后自动解读。" if self.hud_enabled else "已改为先校对再生成。")

    def opacity(self, value):
        self.root.attributes("-alpha", int(value)/100)
        self.opacity_label.configure(text=f"不透明度 {int(value)}%")

    def exclude(self, event):
        # Do not let a live translation region re-OCR the code window.
        if event.widget is self.root and self.root.state() != "iconic":
            self.clear_hud()
            hwnd = wt.HWND(U.GetParent(self.root.winfo_id()))
            U.SetWindowDisplayAffinity(hwnd, 0x11)

    def button(self, parent, text, callback, side="left", *, icon=None, primary=False,
               tab=False, plain=False, pad=14, min_width=0):
        color = self.primary if primary else parent["bg"] if plain else self.tile
        ink = self.on_primary if primary else self.mute if plain or tab else self.ink
        b = Button(parent, text, callback, color=color, ink=ink, dim=self.mute, icon=icon,
                   hover=self.pressed if primary else self.hover, pad=pad, min_width=min_width,
                   size=15 if tab else 14, height=34 if tab else 37,
                   radius=18 if self.theme == THEMES[2] else 8 if self.dark else 10, bold=primary or tab)
        b.pack(side=side, padx=0 if tab or plain else 4)
        return b

    def label(self, parent, text, fg, size, bold=False):
        return tk.Label(parent, text=text, fg=fg, bg=parent["bg"], bd=0,
                        font=("Microsoft YaHei UI", -size, "bold" if bold else "normal"))

    @property
    def box(self):
        return self.output if self.viewing else self.source

    def text(self):
        return self.source.get("1.0", "end-1c")

    def select_all(self, e):
        e.widget.tag_add("sel", "1.0", "end-1c")
        return "break"

    def draw_numbers(self, *args):
        if args:
            self.ybar.set(*args)
            self.visibility(self.ybar, *args)
        box = self.box
        self.gutter.delete("all")
        self.gutter.create_line(48, 0, 48, self.gutter.winfo_height(), fill=self.line)
        n = int(box.index("@0,0").split(".")[0])
        last = int(box.index("end-1c").split(".")[0])
        while n <= last and (info := box.dlineinfo(f"{n}.0")) is not None:
            value = self.row_map[n-1] if self.viewing and n <= len(self.row_map) else n
            if value:
                self.gutter.create_text(32, info[1]+info[3]//2, text=str(value), anchor="e",
                                        fill=self.mute, font=("Consolas", -15))
            n += 1

    @staticmethod
    def visibility(bar, low, high):
        needed = float(low) > 0 or float(high) < .99999
        if needed and not bar.winfo_manager():
            bar.grid()
        elif not needed and bar.winfo_manager():
            bar.grid_remove()

    def scroll_x(self, low, high):
        self.xbar.set(low, high)
        self.visibility(self.xbar, low, high)

    def highlight(self, box):
        for name in TOKEN.groupindex:
            box.tag_remove(name, "1.0", "end")
        if box.compare("end-1c", ">", "325.0"):
            return
        for i, line in enumerate(box.get("1.0", "end-1c").split("\n"), 1):
            if box is self.output and self.row_map[i-1] is None:
                box.tag_add("note", f"{i}.0", f"{i+1}.0")
                indent = len(line) - len(line.lstrip())
                box.tag_add("explanation", f"{i}.{indent}", f"{i}.end")
            elif len(line) <= 1000:
                for match in TOKEN.finditer(line):
                    box.tag_add(match.lastgroup, f"{i}.{match.start()}", f"{i}.{match.end()}")

    def modified(self, event=None):
        if not self.source.edit_modified():
            return
        self.source.edit_modified(False)
        self.frame_id = None
        self.result = None
        self.demo = False
        self.annotated.configure(state="disabled")
        self.meta.configure(text=f"{self.source.index('end-1c').split('.')[0]} 行")
        if self.color_job:
            self.root.after_cancel(self.color_job)
        self.color_job = self.root.after(140, self.recolor)
        self.draw_numbers()

    def recolor(self):
        self.color_job = None
        self.highlight(self.source)

    def replace(self, code, capture=None):
        self.frame_id = None
        self.capture_info = capture
        self.result = None
        self.demo = False
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.configure(state="disabled")
        self.summary.configure(text="")
        self.source.delete("1.0", "end")
        self.source.insert("1.0", code.replace("\r\n", "\n").replace("\r", "\n"))
        self.source.mark_set("insert", "1.0")
        self.source.edit_reset()
        self.source.edit_modified(False)
        self.highlight(self.source)
        self.view(False)

    def clear(self):
        if not self.job:
            self.notes_cache.clear()
            self.replace("")

    def paste(self, event=None):
        if not self.job:
            try:
                code = self.root.clipboard_get()
                if not code.strip() or "\0" in code:
                    raise ValueError
                if len(code) > 12000:
                    self.status.configure(text="内容过长，请分段粘贴，每次不超过 12000 字符。")
                else:
                    self.replace(code)
            except (tk.TclError, ValueError):
                self.status.configure(text="剪贴板没有可用的代码文本。")
        return "break"

    def copy_text(self, event=None):
        with_notes = self.viewing and not self.peek
        text = self.output.get("1.0", "end-1c") if with_notes else self.text()
        if text:
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(text)
                self.status.configure(text="已复制带注释的文本。" if with_notes else "已复制原码。")
            except tk.TclError:
                self.status.configure(text="剪贴板正忙，请重试。")
        return "break"

    def finish(self, result, demo=False):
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

    def view(self, use_notes):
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
        self.original.configure(bg=self.tile if use_notes else self.active,
                                hover=self.hover if use_notes else self.pressed,
                                fg=self.ink if use_notes else self.on_primary)
        self.annotated.configure(bg=self.active if use_notes else self.tile,
                                 hover=self.pressed if use_notes else self.hover,
                                 fg=self.on_primary if use_notes else self.ink,
                                 state="normal" if self.result else "disabled")
        if use_notes:
            if self.capture_info and len(self.text().split("\n")) == self.capture_info[3]:
                self.project.pack(side="right", padx=4, before=self.action)
            else:
                self.project.pack_forget()
            self.summary.configure(text=self.result["summary"])
            self.summary_icon.configure(text="✦")
            prefix = "示例  ·  " if self.demo else "本地提示  ·  " if self.result.get("local") else ""
            self.meta.configure(text=prefix + self.result["language"] + "   ·   " +
                                str(len(self.result["comments"])) + " 条注释")
            self.status.configure(text="按住空格看源码，双击复制全文。")
            if self.capture_info:
                self.status.configure(text="点选区旁的「展开」查看全文，Alt + C 收起。")
            if comment_format(self.result["language"])[0] == "▸ ":
                self.status.configure(text="此格式仅供阅读，▸ 标记的解释不属于源码。")
            self.action.configure(text="编辑源码", icon="back", bg=self.paper, fg=self.accent, hover=self.hover)
            self.copy.configure(text="复制解读")
        else:
            self.project.pack_forget()
            self.summary.configure(text=f"点击「生成注释」会将下方代码发送给 {self.provider()}，请先移除敏感信息。")
            self.summary_icon.configure(text="ⓘ")
            self.meta.configure(text=f"{self.source.index('end-1c').split('.')[0]} 行")
            self.status.configure(text=f"{self.model_name}  ·  思考强度 {crow_models.LEVELS[self.effort]}")
            self.action.configure(text="生成注释", icon="spark", bg=self.primary, fg=self.on_primary,
                                  hover=self.pressed)
            self.copy.configure(text="复制源码")
        self.box.focus_set()
        self.root.after_idle(self.draw_numbers)

    def peek_source(self, on):
        if self.viewing and self.peek != on:
            self.peek = on
            self.output.tag_configure("note", elide=on)
            self.root.after_idle(self.draw_numbers)
        return "break"

    def generate(self):
        if self.settings:
            self.show()
        elif self.job:
            self.job.set()
            self.status.configure(text="正在取消…")
        elif self.viewing:
            self.view(False)
        elif self.provider() in (crow_models.DEEPSEEK, crow_models.QWEN) and not self.service[2]:
            self.configure_service()
        elif self.text().strip():
            code = self.text()
            service, effort, model = self.service, self.effort, self.model_name
            fast = service is None and crow_models.fast_enabled(model)
            self.cache_key = hashlib.sha256(repr((code, service, effort, model)).encode()).digest()
            if self.cache_key in self.notes_cache:
                self.finish(self.notes_cache[self.cache_key])
                self.update_hud(self.result, final=True)
                self.status.configure(text="已复用本次运行的注释，未请求模型。")
                return "break"
            def request(cancel):
                def preview(result):
                    if not cancel.is_set():
                        self.events.put(("preview", (cancel, result)))
                return explain(code, cancel, service, effort, model, preview, fast=fast)
            self.run("model", request)
            # The network request is already running. Only display local
            # syntax hints if we can identify an operation in this snippet.
            self.quick_result = quick_preview(code)
            if self.quick_result:
                if self.hud_pending:
                    self.update_hud(self.quick_result)
                self.finish(self.quick_result)
                self.busy(True)
                self.progress_text = None
                self.show_progress()
        else:
            self.status.configure(text="请先粘贴、输入或框选一段代码。")
        return "break"

    def busy(self, on):
        state = "disabled" if on else "normal"
        for w in (self.capture_button, self.paste_button, self.clear_button, self.project,
                  self.source, self.original, self.model_btn, self.hud_button, self.theme_button):
            w.configure(state=state)
        self.annotated.configure(state="normal" if not on and self.result else "disabled")
        self.action.configure(text="取消" if on else ("编辑源码" if self.viewing else "生成注释"),
                              icon=None if on else ("back" if self.viewing else "spark"))

    def run(self, mode, work):
        cancel = self.job = threading.Event()
        self.started = time.monotonic()
        self.first_result = None
        self.progress_text = None
        self.previous = (self.result, self.demo)
        self.quick_result = None
        self.mode = mode

        def worker():
            try:
                data = work(cancel)
            except (RuntimeError, ValueError, InterruptedError, TimeoutError) as exc:
                data = str(exc)
                kind = "error"
            except Exception:
                data = "解读失败，请稍后重试。" if mode == "model" else "截图识别失败，请粘贴代码。"
                kind = "error"
            else:
                kind = mode
            self.events.put(("result", (cancel, kind, data)))

        # Allow the CLI watchdog to release the subprocess on window close.
        threading.Thread(target=worker, daemon=False).start()
        self.busy(True)
        self.show_progress()

    def show_progress(self):
        if self.job.is_set():
            return
        wait = int(time.monotonic()-self.started)
        msg = self.model_name + " 解读中" if self.mode == "model" else "本地识别中"
        if self.quick_result:
            msg = "本地提示  ·  等待模型解读"
        if self.first_result is not None:
            msg = f"首条结果 {self.first_result:.1f} 秒  ·  继续生成"
        current = f"{msg}…  {wait} s"
        if current != self.progress_text:
            self.status.configure(text=current)
            self.progress_text = current
            if self.hud_pending and not self.hud_result:
                self.hud_message(("正在解读" if self.mode == "model" else "正在识别") + f"  ·  {wait} 秒")

    def preview(self, cancel, result):
        if self.job is not cancel or cancel.is_set():
            return
        if self.first_result is None:
            self.first_result = time.monotonic() - self.started
        if self.hud_pending:
            if result["comments"]:
                self.update_hud(result)
            return
        if result["comments"]:
            scroll = self.output.yview()[0] if self.viewing else 0
            self.finish(result)
            self.output.yview_moveto(scroll)
            self.busy(True)
        else:
            self.summary.configure(text=result["summary"])
        self.progress_text = None
        self.show_progress()

    def receive(self, cancel, kind, data):
        if self.job is not cancel:
            return
        self.job = None
        if (self.first_result is not None or self.quick_result) and (cancel.is_set() or kind == "error"):
            self.result, self.demo = self.previous
            if self.result:
                self.finish(self.result, self.demo)
            self.view(False)
        self.busy(False)
        if cancel.is_set():
            self.status.configure(text="已取消，原码已保留。")
        elif kind == "error":
            if self.quick_result:
                local = dict(self.quick_result, summary="仅本地提示 · " + data)
                self.finish(local)
                self.update_hud(local, final=True)
            elif self.hud_pending:
                self.show()
            self.status.configure(text=data)
        elif kind == "model":
            if len(self.notes_cache) >= 12:
                self.notes_cache.pop(next(iter(self.notes_cache)))
            self.notes_cache[self.cache_key] = data
            self.finish(data)
            self.update_hud(data, final=True)
            elapsed = time.monotonic() - self.started
            first = f"首条 {self.first_result:.1f} 秒  ·  " if self.first_result is not None else ""
            self.status.configure(text=f"{first}完成 {elapsed:.1f} 秒  ·  {self.model_name}")
        elif data[0].strip():
            self.replace(data[0], data[1])
            self.frame_id = data[3]
            self.status.configure(text="本地识别完成，请校对数字、标点和缩进。")
            if self.hud_pending:
                self.begin_hud()
            elif data[2]:
                # Opening the companion during OCR changes the output view,
                # not the automatic request already started by the hotkey.
                self.generate()
        else:
            if self.hud_pending:
                self.show()
            self.status.configure(text="没有识别到代码，请放大字号后重试，或直接粘贴。")

    def clear_hud(self):
        self.hud_pending = False
        self.hud_area = self.hud_result = None
        self.inline.hide()
        self.companion.hide()

    def dismiss_hud(self):
        # Only an explicit close cancels the request. Losing the original
        # screen coordinates must not silently throw away a result.
        if self.hud_pending and self.job:
            self.job.set()
        self.clear_hud()

    def hud_message(self, title, detail=""):
        if self.hud_area:
            try:
                self.companion.display(self.hud_area, title, detail)
            except (OSError, tk.TclError):
                self.show()

    def detach_hud(self):
        if self.hud_result:
            self.hud_card(self.hud_result)
        elif self.hud_pending:
            self.hud_message("正在解读…")

    def hud_card(self, result):
        notes = result["comments"]
        rows = [result["summary"]]
        for number, note in sorted(notes.items())[:3]:
            rows.append(f"第 {number} 行   {note[:55]}" + ("…" if len(note) > 55 else ""))
        if len(notes) > 3:
            rows.append(f"展开查看全部 {len(notes)} 条注释")
        self.hud_message("本地提示" if result.get("local") else "选段解读", "\n".join(rows))

    def begin_hud(self):
        area, snapshot, boxes, _ = self.capture_info
        if (not boxes or len(self.text()) > 12000 or self.capture_info[3] > 300
                or self.provider() in (crow_models.DEEPSEEK, crow_models.QWEN) and not self.service[2]):
            self.show()
            self.status.configure(text="请检查选段长度、识别结果或模型密钥。")
            return
        try:
            n = min(boxes, key=lambda line: boxes[line][2])
            self.inline.show(area, snapshot, boxes, {n: "解读中…"}, "· ", .7, pending=True)
        except (OSError, RuntimeError, tk.TclError):
            # Captured text is still valid. Show the answer in the companion
            # when the editor moved or the transparent layer is unavailable.
            self.inline.hide()
        self.generate()

    def update_hud(self, result, final=False):
        if not self.hud_pending:
            return
        prefix, end = comment_format(result["language"])
        if end:
            prefix = "▸ "
        try:
            count = self.inline.refresh(self.capture_info[2], result["comments"], prefix, self.alpha.get()/100)
        except (OSError, RuntimeError, tk.TclError):
            self.inline.hide()
            count = 0
        self.hud_result = result
        if final:
            self.hud_pending = False
        if count and result.get("local"):
            self.hud_message("本地提示 · AI 未完成" if final else "本地提示 · AI 解读中")
        elif count:
            self.hud_message(f"{count} 条行尾注释" if final else f"已显示 {count} 条…")
        else:
            if final:
                self.inline.hide()
            self.hud_card(result)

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
        active = enabled and self.hotkey.active()
        pending = enabled and not active and time.monotonic()-self.shortcut_since < .8
        state = enabled, active, pending
        if not force and state == self.last_key:
            return
        previous, self.last_key = self.last_key, state
        text = "Alt + C" if active or not enabled else "注册中" if pending else "已占用"
        self.key_btn.configure(text=text, switch=active, fg=self.ink if active else self.mute)
        if enabled and not active and not pending:
            self.status.configure(text="Alt + C 被占用，释放后会自动重试。")
        elif not self.job and (force or (previous and previous[1] != active)):
            self.status.configure(text="Alt + C 已启用，翻译或解读运行时可用。" if active
                                  else "正在注册 Alt + C…" if pending else "Alt + C 已关闭。")

    def yield_capture(self):
        """Remove each stage of the screen operation before releasing the desktop."""
        if self.selection:
            self.end_selection(background=True)
        if self.capture_timer is not None:
            self.root.after_cancel(self.capture_timer)
            self.capture_timer = None
            if self.root.state() == "withdrawn":
                self.root.iconify()
        if self.job and (self.mode == "ocr" or self.hud_pending):
            self.job.set()
            self.job = None  # queued previews and completions no longer match
            self.busy(False)
            self.status.configure(text="已切换框选，原码已保留。")
        self.clear_hud()
        self.capture_ticket = None
        crow_shortcut.captures.release()

    def check_capture(self):
        if self.capture_ticket is None:
            return
        current = crow_shortcut.captures.current()
        if current != self.capture_ticket and not (current & 1):
            self.yield_capture()
        elif not (self.selection or self.capture_timer or self.hud_pending or
                  self.inline.window or self.companion.win or (self.job and self.mode == "ocr")):
            self.capture_ticket = None
            crow_shortcut.captures.release()

    def request_capture(self, ticket):
        if not (ticket and ticket & 1) or ticket != crow_shortcut.captures.current() or ticket == self.last_request:
            return
        self.last_request = ticket
        if self.capture_ticket and ticket - self.capture_ticket > 2:
            # C -> X -> C can finish before the reader's next poll.
            self.yield_capture()
        if self.selection:
            self.end_selection()
            return
        if self.capture_timer is not None:
            self.root.after_cancel(self.capture_timer)
            self.capture_timer = None
            if self.hud_pending:
                self.dismiss_hud()
                self.root.iconify()
            else:
                self.show()
            return
        if self.hud_pending or self.inline.window or self.companion.win:
            self.dismiss_hud()
            return
        if self.settings:
            self.show()
        elif self.job:
            self.show()
            self.status.configure(text="请先取消或等待当前任务完成。")
        else:
            self.capture(auto=self.hud_enabled, ticket=ticket)

    def show(self):
        self.clear_hud()
        self.root.deiconify()
        self.root.lift()
        U.SetForegroundWindow(wt.HWND(U.GetParent(self.root.winfo_id())))
        if self.settings:
            self.settings.deiconify()
            self.settings.lift()
            self.settings.focus_force()
        else:
            self.box.focus_force()

    def capture(self, auto=False, ticket=None):
        self.theme_menu.close()
        if self.settings:
            self.show()
            return
        if self.job or self.selection:
            return
        switch = crow_shortcut.captures
        ticket = switch.request(True) if ticket is None else ticket
        if ticket != switch.current():
            return
        if not switch.acquire(ticket):
            self.root.after(10, self.capture, auto, ticket)
            return
        self.capture_ticket = ticket
        # Load language data while the user draws. This reads no screen pixels.
        from crow_overlay_app.ocr.code import prewarm
        threading.Thread(target=prewarm, daemon=True).start()
        self.root.withdraw()
        self.clear_hud()
        self.hud_pending = auto
        win = self.selection = tk.Toplevel(self.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", .19 if auto else .35)
        x, y, w, h = [U.GetSystemMetrics(i) for i in range(76, 80)]
        pad = tk.Canvas(win, bg="#102043", cursor="crosshair", highlightthickness=0)
        pad.pack(fill="both", expand=True)
        win.geometry(f"{w}x{h}+0+0")
        win.deiconify()
        win.update_idletasks()
        hwnd = wt.HWND(U.GetParent(win.winfo_id()))
        style = U.GetWindowLongW(hwnd, -20)
        U.SetWindowLongW(hwnd, -20, style & ~(0x20 | 0x08000000))
        U.SetWindowPos(hwnd, wt.HWND(-1), x, y, w, h, 0x40)
        U.SetForegroundWindow(hwnd)
        U.SetWindowDisplayAffinity(hwnd, 0x11)
        pad.create_text(U.GetSystemMetrics(0)//2-x, 47-y, fill="white",
                        text=(f"松手发送给 {self.provider()}    ·    右键取消" if auto else "框选代码    ·    右键取消"),
                        font=("Microsoft YaHei UI", -20, "bold"))
        self.anchor = None

        def down(e):
            if self.selection is not win:
                return
            pad.grab_set()
            self.anchor = e.x_root, e.y_root

        def drag(e):
            if self.selection is win and self.anchor:
                pad.delete("box")
                a, b = self.anchor
                pad.create_rectangle(a-x, b-y, e.x, e.y, outline="#00ffcb",
                                     width=4, fill="white", tags="box")

        def up(e):
            if self.selection is not win or not self.anchor:
                return
            if self.picker_escape.cancelled() or ticket != switch.current():
                if ticket + 2 == switch.current():
                    self.last_request = ticket + 2
                self.end_selection(background=True)
                return
            a, b = self.anchor
            if abs(a-e.x_root) < 22 or abs(b-e.y_root) < 10:
                self.anchor = None
                pad.delete("box")
                if pad.grab_current() == pad:
                    pad.grab_release()
                return
            self.end_selection((min(a, e.x_root), min(b, e.y_root),
                                max(a, e.x_root), max(b, e.y_root)))

        pad.bind("<Button-1>", down)
        pad.bind("<B1-Motion>", drag)
        pad.bind("<ButtonRelease-1>", up)
        win.bind("<Button-3>", lambda e: self.end_selection())
        win.bind("<Escape>", lambda e: self.end_selection())
        pad.focus_force()
        self.picker_escape = crow_shortcut.SelectionEscape(
            lambda: self.events.put(("cancel_picker", win)))

        def guard():
            if self.selection is not win:
                return
            if self.picker_escape.cancelled() or not (switch.current() & 1):
                self.end_selection(background=True)
                return
            if crow_shortcut.picker_obscured(hwnd):
                U.SetWindowPos(hwnd, wt.HWND(-1), 0, 0, 0, 0, 0x13)
            win.after(30, guard)
        win.after(16, guard)

    def end_selection(self, area=None, background=False):
        if not self.selection:
            return
        win, self.selection = self.selection, None
        self.anchor = None
        grabbed = win.grab_current()
        if grabbed and grabbed.winfo_toplevel() == win:
            grabbed.grab_release()
        if self.picker_escape:
            self.picker_escape.close()
            self.picker_escape = None
        win.destroy()
        if area:
            self.capture_timer = self.root.after(16, self.read_region, area)
        elif background or self.hud_pending:
            self.hud_pending = False
            self.root.iconify()
        else:
            self.show()
        return "break"

    def read_region(self, area):
        self.capture_timer = None
        if self.capture_ticket != crow_shortcut.captures.current():
            self.yield_capture()
            return
        try:
            from crow_overlay_app.ocr.code import recognize_layout
            im = grab_region(area)
        except Exception:
            self.show()
            self.status.configure(text="请检查截图权限和 Pillow，或改用粘贴。")
            return
        auto = self.hud_pending
        if auto:
            self.root.iconify()
            self.hud_area = area
        else:
            self.show()
        # Reuse only a pixel-identical last selection with unedited text.
        # A different origin is fine because line boxes are crop-relative.
        frame_id = (im.size, hashlib.sha256(im.tobytes()).digest())
        if self.capture_info and self.frame_id == frame_id:
            _, snapshot, boxes, count = self.capture_info
            self.capture_info = area, snapshot, boxes, count
            if auto:
                self.view(False)
                self.begin_hud()
            else:
                self.view(False)
                self.status.configure(text="选区相同，已复用本地识别结果，请校对。")
            return

        def read(_):
            code, boxes = recognize_layout(im)
            return code, (area, im.convert("L"), boxes, len(code.split("\n"))), auto, frame_id
        self.run("ocr", read)

    def project_notes(self):
        if self.settings:
            self.show()
            return
        if not self.viewing or not self.capture_info or self.job:
            return
        self.root.iconify()
        self.capture_ticket = crow_shortcut.captures.request(True)
        self.capture_timer = self.root.after(280, self.place_notes)

    def place_notes(self):
        self.capture_timer = None
        if self.capture_ticket != crow_shortcut.captures.current():
            self.yield_capture()
            return
        if self.root.state() != "iconic" or not self.capture_info or not self.result:
            return
        if not crow_shortcut.captures.acquire(self.capture_ticket):
            self.capture_timer = self.root.after(10, self.place_notes)
            return
        area, snapshot, boxes, _ = self.capture_info
        prefix = comment_format(self.result["language"])[0]
        if prefix in ("/* ", "<!-- "):
            prefix = "▸ "
        try:
            count = self.inline.show(area, snapshot, boxes, self.result["comments"], prefix,
                                     self.alpha.get()/100)
            self.hud_area = area
            self.hud_result = self.result
            self.hud_message(f"{count} 条行尾注释")
        except (RuntimeError, OSError, tk.TclError) as exc:
            self.inline.hide()
            self.show()
            self.status.configure(text=str(exc) if isinstance(exc, RuntimeError)
                                  else "无法贴回，请检查选区后重试。")

    def poll(self):
        if time.monotonic() - self.last_theme_check > 1.1 and self.root.state() != "withdrawn":
            self.last_theme_check = time.monotonic()
            self.switch_theme(theme_name())
        if self.capture_event and K.WaitForSingleObject(self.capture_event, 0) == 0:
            self.request_capture(crow_shortcut.captures.current())
        # A second Alt+C toggles the picker off. A translation supersedes it
        # even if the reader is waiting for OCR or the model.
        self.check_capture()
        self.sync_key()
        if self.event and K.WaitForSingleObject(self.event, 0) == 0 and not self.selection:
            self.show()
        if self.job:
            self.show_progress()
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            if kind in ("result", "preview"):
                self.check_capture()
            if kind == "result":
                self.receive(*value)
            elif kind == "preview":
                self.preview(*value)
            elif kind == "capture":
                self.request_capture(value)
            elif kind == "cancel_picker" and self.selection is value:
                self.end_selection()
        self.check_capture()
        self.root.after(15 if self.job or self.selection or self.last_key[0] or self.capture_ticket else 180, self.poll)

    def escape(self, event):
        if self.job:
            self.generate()
        elif self.selection:
            self.end_selection()
        else:
            self.root.iconify()
        return "break"

    def close(self):
        self.theme_menu.close()
        if self.job:
            self.job.set()
        self.hotkey.close()
        if self.picker_escape:
            self.picker_escape.close()
        self.clear_hud()
        # The reader owns this Tk interpreter. Stop its queued callbacks
        # before destroying the settings and editor widgets together.
        for timer in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.tk.call("after", "cancel", timer)
        self.root.destroy()
        crow_shortcut.captures.release()


def main():
    U.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
    capture = "--capture" in sys.argv
    if capture:
        supplied = next((s for s in sys.argv if s.startswith("--ticket=")), None)
        ticket = int(supplied.split("=", 1)[1]) if supplied else crow_shortcut.captures.request(True)
        if ticket != crow_shortcut.captures.current():
            return
    request = wt.HANDLE(K.CreateEventW(None, False, capture, r"Local\CrowCodeReaderCapture"))
    event = K.CreateEventW(None, False, False, r"Local\CrowCodeReaderShow")
    existing = K.GetLastError() == 183
    if event:
        event = wt.HANDLE(event)
    if existing and event:
        K.SetEvent(request if capture else event)
        return
    root = tk.Tk()
    if capture:
        root.withdraw()
        K.SetEvent(request)
    Reader(root, event, request)
    root.mainloop()
    for handle in (event, request):
        if handle:
            K.CloseHandle(handle)


if __name__ == "__main__":
    main()
