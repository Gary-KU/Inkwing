"""Optional Windows code reader. Run independently of the translation hotkeys."""
import ctypes as ct
from ctypes import wintypes as wt
import queue
from pathlib import Path
from urllib.parse import urlsplit
import re
import threading
import time
import tkinter as tk
from tkinter import ttk
import winreg

from crow_code_engine import explain, validate_service
from crow_inline import Inline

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


def hotkey_thread(stop, events):
    # Win32 routes WM_HOTKEY to the registering thread. Never register Esc or X.
    if not U.RegisterHotKey(None, 4, 0x4001, ord("C")):
        events.put(("conflict", stop))
        return
    msg = wt.MSG()
    try:
        while not stop.wait(.05):
            if U.PeekMessageW(ct.byref(msg), None, 0x312, 0x312, 1):
                events.put(("capture", stop))
    finally:
        U.UnregisterHotKey(None, 4)


def dark_mode():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return not winreg.QueryValueEx(key, "AppsUseLightTheme")[0]
    except OSError:
        return False


class Reader:
    def __init__(self, root, event=None):
        self.root, self.event = root, event
        self.inline = Inline(root)
        self.capture_info = None
        self.service = self.settings = None
        self.events = queue.Queue()
        self.job = self.hotkey = self.selection = self.result = None
        self.peek = self.demo = self.viewing = False
        self.color_job = None
        self.row_map = []
        self.dark = dark_mode()
        if self.dark:
            self.bg, self.paper, self.ink, self.mute = "#22242d", "#171a23", "#f0f3fc", "#a7afc6"
            self.tile, self.active, self.accent, self.note = "#323643", "#38466c", "#b1c6ff", "#72dfb9"
            colors = ["#cfacff", "#ffd193", "#ffc08e", "#8dcaff", "#93a2ba"]
        else:
            self.bg, self.paper, self.ink, self.mute = "#f1f4fa", "#ffffff", "#1c2236", "#52607a"
            self.tile, self.active, self.accent, self.note = "#e4e9f4", "#d6e1ff", "#274cc9", "#007757"
            colors = ["#7636aa", "#9f4000", "#b04b0d", "#155bc0", "#64738c"]
        root.title("小乌鸦  ·  代码解读")
        icon = Path(__file__).with_name("crow.ico")
        if icon.exists():
            root.iconbitmap(str(icon))
        root.configure(bg=self.bg)
        root.geometry("828x620")
        root.minsize(740, 500)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", self.escape)
        root.bind("<Map>", self.exclude)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TScrollbar", background=self.tile, troughcolor=self.paper,
                        bordercolor=self.paper, arrowcolor=self.mute, gripcount=0,
                        lightcolor=self.tile, darkcolor=self.tile, arrowsize=13)
        style.map("TScrollbar", background=[("active", self.active)])

        header = tk.Frame(root, bg=self.bg)
        header.pack(fill="x", padx=18, pady=(15, 12))
        logo = tk.Canvas(header, width=43, height=40, bg=self.bg, highlightthickness=0)
        logo.pack(side="left", padx=(0, 7))
        logo.create_oval(1, 4, 37, 39, fill="#111523", outline="")
        logo.create_oval(6, 1, 15, 10, fill="#111523", outline="")
        logo.create_polygon(30, 20, 43, 22, 30, 26, fill="#ffb943", outline="")
        for x in (14, 25):
            logo.create_oval(x-4, 12, x+4, 21, fill="white", outline="")
            logo.create_oval(x-1, 14, x+3, 19, fill="#111523", outline="")
        logo.create_oval(8, 23, 14, 26, fill="#ff899b", outline="")
        self.label(header, "代码解读", self.ink, 19, True).pack(side="left", padx=(0, 20))
        self.capture_button = self.button(header, "框选代码", self.capture)
        self.paste_button = self.button(header, "粘贴代码", self.paste)
        self.clear_button = self.button(header, "清空", self.clear)
        self.use_hotkey = tk.BooleanVar()
        tk.Checkbutton(header, text="启用 Alt + C 框选", variable=self.use_hotkey,
                       command=self.toggle_key, bg=self.bg, fg=self.mute, selectcolor=self.paper,
                       activebackground=self.bg, activeforeground=self.ink, cursor="hand2",
                       font=("Microsoft YaHei UI", -13), bd=0, highlightthickness=0).pack(side="right")
        self.alpha = tk.IntVar(value=94)
        scale = tk.Scale(header, variable=self.alpha, from_=55, to=100, length=82, width=5,
                         showvalue=False, orient="horizontal", bg=self.bg, troughcolor=self.active,
                         activebackground=self.accent, highlightthickness=0, sliderlength=13,
                         relief="flat", cursor="hand2", command=self.opacity)
        scale.pack(side="right", padx=(0, 10))
        self.opacity_label = self.label(header, "不透明度 94%", self.mute, 13)
        self.opacity_label.pack(side="right", padx=5)
        self.opacity(94)

        self.footer = tk.Frame(root, bg=self.bg)
        self.footer.pack(side="bottom", fill="x", padx=18, pady=13)
        self.action = self.button(self.footer, "生成注释", self.generate, "right")
        self.action.configure(bg="#365fea", fg="white", activebackground="#244bca",
                              activeforeground="white", disabledforeground="#b4c4ff", padx=19)
        self.copy = self.button(self.footer, "复制", self.copy_text, "right")
        self.status = self.label(self.footer, "", self.mute, 13)
        self.status.configure(justify="left", anchor="w", wraplength=393)
        self.status.pack(fill="x", expand=True, side="left")
        self.panel = tk.Frame(root, bg=self.paper)
        self.panel.pack(fill="both", expand=True, padx=18)
        bar = tk.Frame(self.panel, bg=self.paper)
        bar.pack(fill="x", padx=12, pady=(11, 9))
        self.original = self.button(bar, "原码", lambda: self.view(False))
        self.annotated = self.button(bar, "中文注释", lambda: self.view(True))
        self.project = self.button(bar, "贴回行尾", self.project_notes)
        self.project.configure(fg=self.note)
        self.model_btn = self.button(bar, "模型设置", self.configure_service, "right")
        self.meta = self.label(bar, "", self.mute, 13)
        self.meta.pack(side="right", padx=6)
        self.summary = self.label(self.panel, "", self.ink, 15)
        self.summary.configure(justify="left", anchor="w", wraplength=720, pady=5)
        self.panel.bind("<Configure>", lambda e: self.summary.configure(wraplength=max(250, e.width-40)))
        self.editor = tk.Frame(self.panel, bg=self.paper)
        self.editor.pack(fill="both", expand=True, padx=8, pady=(4, 7))
        self.editor.columnconfigure(1, weight=1)
        self.editor.rowconfigure(0, weight=1)
        self.gutter = tk.Canvas(self.editor, width=45, bg=self.paper, highlightthickness=0)
        self.gutter.grid(row=0, column=0, sticky="ns")
        self.ybar = ttk.Scrollbar(self.editor, orient="vertical")
        self.ybar.grid(row=0, column=2, sticky="ns")
        self.xbar = ttk.Scrollbar(self.editor, orient="horizontal")
        self.xbar.grid(row=1, column=1, sticky="ew")
        self.source, self.output = [
            tk.Text(self.editor, bg=self.paper, fg=self.ink, selectbackground=self.active,
                    selectforeground=self.ink, insertbackground=self.accent, padx=9, pady=3,
                    bd=0, highlightthickness=0, font=("Consolas", -17), tabs=("40",),
                    spacing1=3, spacing3=3, width=1, height=1, wrap="none",
                    undo=editable, maxundo=60, cursor="xterm")
            for editable in (True, False)]
        for box in (self.source, self.output):
            for token, color in zip(("keyword", "string", "number", "call", "comment"), colors):
                box.tag_configure(token, foreground=color)
            box.tag_configure("note", foreground=self.note, wrap="char")
            box.tag_configure("explanation", font=("Microsoft YaHei UI", -15))
            box.tag_raise("sel")
            box.bind("<Configure>", lambda e: self.draw_numbers())
            box.bind("<Control-a>", self.select_all)
        self.source.bind("<<Modified>>", self.modified)
        self.output.bind("<KeyPress-space>", lambda e: self.peek_source(True))
        self.output.bind("<KeyRelease-space>", lambda e: self.peek_source(False))
        self.output.bind("<FocusOut>", lambda e: self.peek_source(False))
        self.output.bind("<<Paste>>", self.paste)
        self.output.bind("<Double-Button-1>", self.copy_text)
        self.replace(SAMPLE)
        self.finish(DEMO, demo=True)
        root.after(70, self.poll)

    def configure_service(self):
        if self.settings or self.job:
            return
        win = self.settings = tk.Toplevel(self.root)
        win.title("解读模型")
        win.transient(self.root)
        win.configure(bg=self.bg, padx=20, pady=18)
        win.resizable(False, False)
        win.bind("<Map>", lambda e: U.SetWindowDisplayAffinity(
            wt.HWND(U.GetParent(win.winfo_id())), 0x11) if e.widget is win else None)
        self.label(win, "选择解读服务", self.ink, 17, True).pack(anchor="w")
        self.label(win, "默认使用已登录的 Codex CLI，也可填写自己的兼容接口。", self.mute, 13).pack(anchor="w", pady=8)
        fields = []
        defaults = self.service or ("https://api.openai.com/v1/chat/completions", "", "")
        for i, name in enumerate(("完整接口地址", "模型名称", "API Key（仅本次运行使用）")):
            self.label(win, name, self.mute, 13).pack(anchor="w", pady=(10, 4))
            field = tk.Entry(win, width=52, relief="flat", bg=self.paper, fg=self.ink,
                             insertbackground=self.ink, font=("Consolas", -15),
                             show="*" if i == 2 else "")
            field.insert(0, defaults[i])
            field.pack(fill="x", ipady=7)
            fields.append(field)
        message = self.label(win, "仅向你选择的服务发送代码。请核对网址后再填写密钥。", self.accent, 13)
        message.pack(anchor="w", pady=15)
        row = tk.Frame(win, bg=self.bg)
        row.pack(fill="x")

        def close(event=None):
            self.settings = None
            win.destroy()

        def choose(api):
            try:
                self.service = validate_service(tuple(e.get() for e in fields)) if api else None
            except ValueError as exc:
                message.configure(text=str(exc))
                return
            close()
            self.view(self.viewing)
            self.status.configure(text="当前服务 · " + self.provider())

        self.button(row, "使用 Codex CLI", lambda: choose(False))
        self.button(row, "使用此接口", lambda: choose(True), "right")
        self.button(row, "取消", close, "right")
        win.protocol("WM_DELETE_WINDOW", close)
        win.bind("<Escape>", close)
        win.grab_set()
        fields[1].focus_set()

    def provider(self):
        return urlsplit(self.service[0]).hostname if self.service else "Codex"

    def opacity(self, value):
        self.root.attributes("-alpha", int(value)/100)
        self.opacity_label.configure(text=f"不透明度 {int(value)}%")

    def exclude(self, event):
        # Do not let a live translation region re-OCR the code window.
        if event.widget is self.root:
            self.inline.hide()
            hwnd = wt.HWND(U.GetParent(self.root.winfo_id()))
            U.SetWindowDisplayAffinity(hwnd, 0x11)

    def button(self, parent, text, callback, side="left"):
        b = tk.Button(parent, text=text, command=callback, bg=self.tile, fg=self.ink,
                      activebackground=self.active, activeforeground=self.accent,
                      disabledforeground=self.mute, relief="flat", borderwidth=0,
                      highlightthickness=0, padx=12, pady=6, font=("Microsoft YaHei UI", -14),
                      cursor="hand2")
        b.pack(side=side, padx=(0, 6))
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
        box = self.box
        self.gutter.delete("all")
        n = int(box.index("@0,0").split(".")[0])
        last = int(box.index("end-1c").split(".")[0])
        while n <= last and (info := box.dlineinfo(f"{n}.0")) is not None:
            value = self.row_map[n-1] if self.viewing and n <= len(self.row_map) else n
            if value:
                self.gutter.create_text(39, info[1]+info[3]//2, text=str(value), anchor="e",
                                        fill=self.mute, font=("Consolas", -13))
            n += 1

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
        self.box.configure(yscrollcommand=self.draw_numbers, xscrollcommand=self.xbar.set)
        self.original.configure(bg=self.tile if use_notes else self.active,
                                fg=self.ink if use_notes else self.accent)
        self.annotated.configure(bg=self.active if use_notes else self.tile,
                                 fg=self.accent if use_notes else self.ink,
                                 state="normal" if self.result else "disabled")
        if use_notes:
            if self.capture_info and len(self.text().split("\n")) == self.capture_info[3]:
                self.project.pack(side="left", padx=(2, 5))
            else:
                self.project.pack_forget()
            self.summary.configure(text=self.result["summary"])
            self.summary.pack(before=self.editor, fill="x", padx=18, pady=(0, 8))
            prefix = "本地示例   ·   " if self.demo else ""
            self.meta.configure(text=prefix + self.result["language"] + "   ·   " +
                                str(len(self.result["comments"])) + " 条注释")
            self.status.configure(text="按住空格看原码，双击复制全文。")
            if self.capture_info:
                self.status.configure(text="贴回行尾后，滚动代码自动隐藏。从任务栏返回。")
            if comment_format(self.result["language"])[0] == "▸ ":
                self.status.configure(text="此格式仅供阅读，▸ 标记的解释不属于源码。")
            self.action.configure(text="编辑原码")
            self.copy.configure(text="复制解读")
        else:
            self.project.pack_forget()
            self.summary.configure(text=f"点击「生成注释」会将下方代码发送给 {self.provider()}，请先移除敏感信息。")
            self.summary.pack(before=self.editor, fill="x", padx=18, pady=(0, 8))
            self.meta.configure(text=f"{self.source.index('end-1c').split('.')[0]} 行")
            self.status.configure(text="可编辑原码，最多 300 行、12000 字符。")
            self.action.configure(text="生成注释")
            self.copy.configure(text="复制原码")
        self.box.focus_set()
        self.root.after_idle(self.draw_numbers)

    def peek_source(self, on):
        if self.viewing and self.peek != on:
            self.peek = on
            self.output.tag_configure("note", elide=on)
            self.root.after_idle(self.draw_numbers)
        return "break"

    def generate(self):
        if self.job:
            self.job.set()
            self.status.configure(text="正在取消…")
        elif self.viewing:
            self.view(False)
        elif self.text().strip():
            code = self.text()
            self.run("model", lambda cancel: explain(code, cancel, self.service))
        else:
            self.status.configure(text="请先粘贴、输入或框选一段代码。")
        return "break"

    def busy(self, on):
        state = "disabled" if on else "normal"
        for w in (self.capture_button, self.paste_button, self.clear_button, self.project,
                  self.source, self.original, self.model_btn):
            w.configure(state=state)
        self.annotated.configure(state="normal" if not on and self.result else "disabled")
        self.action.configure(text="取消" if on else ("编辑原码" if self.viewing else "生成注释"))

    def run(self, mode, work):
        cancel = self.job = threading.Event()
        self.started = time.monotonic()
        self.mode = mode
        self.busy(True)
        self.show_progress()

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

    def show_progress(self):
        if self.job.is_set():
            return
        wait = int(time.monotonic()-self.started)
        msg = "正在用 " + self.provider() + " 解读" if self.mode == "model" else "本地识别中"
        self.status.configure(text=f"{msg}…  {wait} s")

    def receive(self, cancel, kind, data):
        if self.job is not cancel:
            return
        self.job = None
        self.busy(False)
        if cancel.is_set():
            self.status.configure(text="已取消，原码已保留。")
        elif kind == "error":
            self.status.configure(text=data)
        elif kind == "model":
            self.finish(data)
        elif data[0].strip():
            self.replace(data[0], data[1])
            self.status.configure(text="本地识别完成，请校对数字、标点和缩进。")
        else:
            self.status.configure(text="没有识别到代码，请放大字号后重试，或直接粘贴。")

    def toggle_key(self):
        if self.hotkey:
            self.hotkey.set()
            self.hotkey = None
        if self.use_hotkey.get():
            self.hotkey = threading.Event()
            threading.Thread(target=hotkey_thread, args=(self.hotkey, self.events), daemon=True).start()

    def show(self):
        self.root.deiconify()
        self.root.lift()
        self.box.focus_force()

    def capture(self):
        if self.job or self.selection or self.settings:
            return
        self.root.withdraw()
        self.inline.hide()
        win = self.selection = tk.Toplevel(self.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", .35)
        x, y, w, h = [U.GetSystemMetrics(i) for i in range(76, 80)]
        pad = tk.Canvas(win, bg="#102043", cursor="crosshair", highlightthickness=0)
        pad.pack(fill="both", expand=True)
        win.geometry(f"{w}x{h}+0+0")
        win.deiconify()
        win.update_idletasks()
        U.SetWindowPos(wt.HWND(U.GetParent(win.winfo_id())), -1, x, y, w, h, 0x50)
        U.SetWindowDisplayAffinity(wt.HWND(U.GetParent(win.winfo_id())), 0x11)
        pad.create_text(U.GetSystemMetrics(0)//2-x, 47-y, fill="white",
                        text="框选代码    ·    右键取消", font=("Microsoft YaHei UI", -22, "bold"))
        self.anchor = None

        def down(e):
            self.anchor = e.x_root, e.y_root

        def drag(e):
            if self.anchor:
                pad.delete("box")
                a, b = self.anchor
                pad.create_rectangle(a-x, b-y, e.x, e.y, outline="#00ffcb",
                                     width=4, fill="white", tags="box")

        def up(e):
            if self.anchor:
                a, b = self.anchor
                area = min(a, e.x_root), min(b, e.y_root), max(a, e.x_root), max(b, e.y_root)
                self.end_selection(area if abs(a-e.x_root) >= 22 and abs(b-e.y_root) >= 10 else None)

        pad.bind("<Button-1>", down)
        pad.bind("<B1-Motion>", drag)
        pad.bind("<ButtonRelease-1>", up)
        win.bind("<Button-3>", lambda e: self.end_selection())
        win.bind("<Escape>", lambda e: self.end_selection())
        win.bind("<FocusOut>", lambda e: self.end_selection(background=True) if self.selection is win else None)
        win.focus_force()

    def end_selection(self, area=None, background=False):
        if not self.selection:
            return
        win, self.selection = self.selection, None
        win.destroy()
        if area:
            self.root.after(95, self.read_region, area)
        elif background:
            self.root.iconify()
        else:
            self.show()
        return "break"

    def read_region(self, area):
        try:
            from PIL import ImageGrab
            from crow_code_ocr import recognize_layout
            im = ImageGrab.grab(bbox=area, all_screens=True, include_layered_windows=False)
        except Exception:
            self.show()
            self.status.configure(text="请检查截图权限和 Pillow，或改用粘贴。")
            return
        self.show()
        def read(_):
            code, boxes = recognize_layout(im)
            return code, (area, im.convert("L"), boxes, len(code.split("\n")))
        self.run("ocr", read)

    def project_notes(self):
        if not self.viewing or not self.capture_info or self.job:
            return
        self.root.iconify()
        self.root.after(280, self.place_notes)

    def place_notes(self):
        if self.root.state() != "iconic" or not self.capture_info or not self.result:
            return
        area, snapshot, boxes, _ = self.capture_info
        prefix = comment_format(self.result["language"])[0]
        if prefix in ("/* ", "<!-- "):
            prefix = "▸ "
        try:
            self.inline.show(area, snapshot, boxes, self.result["comments"], prefix,
                             self.alpha.get()/100)
        except (RuntimeError, OSError, tk.TclError) as exc:
            self.inline.hide()
            self.show()
            self.status.configure(text=str(exc) if isinstance(exc, RuntimeError)
                                  else "无法贴回，请检查选区后重试。")

    def poll(self):
        if self.event and K.WaitForSingleObject(self.event, 0) == 0 and not self.selection:
            self.show()
        if self.job:
            self.show_progress()
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            if kind == "result":
                self.receive(*value)
            elif value is self.hotkey and not value.is_set():
                if kind == "conflict":
                    self.use_hotkey.set(False)
                    self.hotkey = None
                    self.status.configure(text="Alt + C 已被占用，请使用「框选代码」。")
                else:
                    self.capture()
        self.root.after(100 if self.job or self.hotkey else 250, self.poll)

    def escape(self, event):
        if self.job:
            self.generate()
        elif self.selection:
            self.end_selection()
        else:
            self.root.iconify()
        return "break"

    def close(self):
        if self.job:
            self.job.set()
        if self.hotkey:
            self.hotkey.set()
        self.root.destroy()


def main():
    U.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
    event = K.CreateEventW(None, False, False, r"Local\CrowCodeReaderShow")
    existing = K.GetLastError() == 183
    if event:
        event = wt.HANDLE(event)
    if existing and event:
        K.SetEvent(event)
        return
    root = tk.Tk()
    Reader(root, event)
    root.mainloop()


if __name__ == "__main__":
    main()
