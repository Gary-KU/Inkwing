"""Tk model settings. Network requests occur only on explicit catalog queries."""
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk

from crow_overlay_app.code_reader import profiles
from crow_overlay_app.config.providers import (
    CODEX,
    CUSTOM,
    DEEPSEEK,
    FAST_MODELS,
    KEY_PROVIDERS,
    LEVELS,
    LOCAL,
    PRESETS,
    QWEN,
    REMEMBERABLE,
    levels,
)
from crow_overlay_app.platform import win32
from crow_overlay_app.ui.controls import surface, titlebar


class Settings:
    def __init__(self, reader):
        self.reader = r = reader
        self.win = win = tk.Toplevel(r.root, class_="CrowModels")
        r.settings = win
        win.title("模型设置")
        win.transient(r.root)
        win.resizable(False, False)
        win.configure(bg=r.bg, padx=22, pady=19)
        win.bind("<Map>", self.protect)
        win.bind("<Escape>", self.close)
        win.protocol("WM_DELETE_WINDOW", self.close)
        if getattr(r, "mark", None):
            win.iconphoto(False, r.mark)
        self.saved = False
        self.generation = 0
        self.responses = queue.Queue()
        self.key = tk.StringVar()
        self.url = tk.StringVar()
        self.model = tk.StringVar()
        self.remember = tk.BooleanVar(value=False)
        self.name = None
        self.soft = getattr(r, "theme", "") == "奶油暖色"
        self.field = "#e4efe1" if self.soft else r.paper
        self.radius = 14 if self.soft else 7 if r.dark else 10
        self.width = 414 if self.soft else 444
        self.setup_style()
        self.form = tk.Frame(win, bg=r.bg)
        self.form.pack(fill="x")
        row, content = self.row("提供商")
        self.provider = self.dropdown(content, state="readonly", values=tuple(PRESETS))
        self.provider.bind("<<ComboboxSelected>>", lambda _: self.choose(self.provider.get()))
        row.pack(fill="x")
        details = tk.Frame(self.form, bg=r.bg)
        details.pack(fill="x", padx=(4 if self.soft else 88, 0), pady=(4, 0))
        self.info = r.label(details, "", r.mute, 12)
        self.info.configure(anchor="w", justify="left", wraplength=self.width - 88)
        self.info.pack(side="left")
        self.key_link = r.button(details, "申请密钥 ↗", self.open_keys, "right", tab=True, pad=6)
        self.key_link.configure(fg=r.accent, bg=r.bg)
        self.url_row = self.entry("接口地址", self.url)
        self.model_row, content = self.row("模型")
        self.test = r.button(content, "获取模型", self.check, "right", pad=10, min_width=80)
        self.test.configure(fg=r.accent)
        self.model_field = tk.Frame(content, bg=r.bg)
        self.model_field.pack(fill="x")
        self.combo = self.dropdown(self.model_field, textvariable=self.model)
        self.key_row = self.entry("API Key", self.key, masked=True)
        self.effort_row, content = self.row("思考强度")
        self.effort_hint = r.label(content, "", r.mute, 13)
        self.effort_hint.configure(anchor="e", width=18)
        self.effort_hint.pack(side="right", padx=(12, 2))
        self.strength = self.dropdown(content, state="readonly")
        self.strength.bind("<<ComboboxSelected>>", self.describe_effort)
        self.url.trace_add("write", self.address_changed)
        self.key.trace_add("write", self.edited)
        self.model.trace_add("write", lambda *_: self.refresh_levels())
        self.memory = tk.Frame(self.form, bg=r.bg)
        self.toggle = r.button(self.memory, "", lambda: self.remember.set(not self.remember.get()),
                               side="right", plain=True, pad=3, min_width=50)
        self.toggle.configure(switch=False)
        self.remember.trace_add("write", lambda *_: self.toggle.configure(switch=self.remember.get()))
        self.memory_label = r.label(self.memory, "", r.ink, 14)
        self.memory_label.configure(cursor="hand2")
        self.memory_label.pack(side="left")
        self.memory_label.bind("<Button-1>", self.toggle.invoke)
        self.memory_hint = r.label(self.memory, "", r.mute, 12)
        self.memory_hint.pack(side="left", padx=(10, 0))
        tk.Frame(win, bg=r.line, width=self.width, height=1).pack(fill="x", pady=(16, 11))
        self.message = r.label(win, "", r.mute, 13)
        self.message.configure(wraplength=self.width, anchor="w", justify="left")
        self.message.pack(fill="x", pady=(0, 12))
        bottom = tk.Frame(win, bg=r.bg)
        bottom.pack(fill="x")
        self.apply = r.button(bottom, "应用设置", self.accept, "right", primary=True,
                              min_width=142 if r.dark else self.width-88)
        self.apply.pack_configure(padx=0)
        r.button(bottom, "取消", self.close, "right", plain=True, min_width=76).pack_configure(padx=6)
        self.choose(profiles.identify(r.service))
        titlebar(win, r.dark, r.bg)
        win.after(100, self.poll)

    def setup_style(self):
        from PIL import Image, ImageDraw, ImageTk
        r = self.reader
        style = ttk.Style(self.win)
        for key, value in (("background", self.field), ("foreground", r.ink),
                           ("selectBackground", r.primary), ("selectForeground", r.on_primary),
                           ("font", ("Microsoft YaHei UI", -15))):
            self.win.option_add(f"*CrowModels*TCombobox*Listbox.{key}", value)
        eye = Image.new("RGBA", (80, 80))
        draw = ImageDraw.Draw(eye)
        draw.line([(3,40), (10,30), (20,22), (30,18), (40,17), (50,18), (60,22), (70,30),
                   (77,40), (70,50), (60,58), (50,62), (40,63), (30,62), (20,58), (10,50),
                   (3,40)], fill=r.mute, width=6, joint="curve")
        draw.ellipse((28,28,52,52), outline=r.mute, width=6)
        self.eye = ImageTk.PhotoImage(eye.resize((20, 20), Image.Resampling.LANCZOS))
        # Keep the arrow image alive for the lifetime of the Tcl theme.
        arrow = "Crow.downarrow"
        image = Image.new("RGBA", (72, 48))
        ImageDraw.Draw(image).line([(14, 16), (34, 35), (54, 16)], fill=r.mute,
                                   width=6, joint="curve")
        image = image.resize((24, 16), Image.Resampling.LANCZOS)
        if arrow not in style.element_names():
            r.root.model_arrow = ImageTk.PhotoImage(image)
            style.element_create(arrow, "image", r.root.model_arrow)
        else:
            r.root.model_arrow.paste(image)
        name = "Model.TCombobox"
        style.layout(name, [(arrow, {"side": "right", "sticky": ""}),
                            ("Combobox.field", {"sticky": "nswe", "children": [
                                ("Combobox.padding", {"sticky": "nswe", "children": [
                                    ("Combobox.textarea", {"sticky": "nswe"})]})]})])
        style.configure(name, padding=(4, 2), foreground=r.ink, insertcolor=r.accent,
                        selectbackground=r.primary, selectforeground=r.on_primary)
        for key in ("fieldbackground", "bordercolor", "background", "lightcolor", "darkcolor"):
            style.map(name, **{key: [("!disabled", self.field)]})
        style.map(name, foreground=[("readonly", "focus", r.accent), ("readonly", r.ink)],
                  selectbackground=[("readonly", self.field)],
                  selectforeground=[("readonly", r.ink)])

    def row(self, title):
        r = self.reader
        row = tk.Frame(self.form, bg=r.bg)
        label = r.label(row, title, r.ink, 13 if self.soft else 14, self.soft)
        if self.soft:
            label.pack(anchor="w", padx=3, pady=(0, 4))
        else:
            label.place(x=0, rely=.5, anchor="w")
        content = tk.Frame(row, bg=r.bg)
        content.pack(fill="x", padx=(0 if self.soft else 88, 0))
        return row, content

    def field_frame(self, parent):
        return surface(parent, self.field, radius=self.radius, fill="x", expand=True,
                       border=None if self.soft else self.reader.line)

    def dropdown(self, parent, **options):
        frame = self.field_frame(parent)
        box = ttk.Combobox(frame, font=("Microsoft YaHei UI", -15), width=8, height=9,
                           style="Model.TCombobox", exportselection=False, **options)
        box.pack(fill="x", padx=(1, 4), ipady=2 if self.soft else 3)
        return box

    def open_keys(self):
        page = PRESETS[self.name].key_page
        if not page:
            return
        try:
            os.startfile(page)
        except OSError:
            self.message.configure(text=f"请在浏览器打开 {page}")

    def protect(self, event):
        if event.widget is self.win:
            win32.set_capture(win32.get_hwnd(self.win))

    def entry(self, name, variable, masked=False):
        r = self.reader
        row, content = self.row(name)
        inner = self.field_frame(content)
        editor = tk.Entry(inner, textvariable=variable, relief="flat", show="•" if masked else "",
                          bg=self.field, fg=r.ink, insertbackground=r.ink, font=("Microsoft YaHei UI", -15),
                          width=8, bd=0, highlightthickness=0, exportselection=not masked)
        if masked:
            self.key_entry = editor
            eye = tk.Label(inner, image=self.eye, bg=self.field, bd=0, cursor="hand2",
                           takefocus=1, highlightbackground=self.field, highlightcolor=r.accent,
                           highlightthickness=1)
            eye.pack(side="right", padx=(5, 5))
            for event in ("<ButtonPress-1>", "<KeyPress-space>"):
                eye.bind(event, lambda _: editor.configure(show=""))
            # Reveal only while held. Never leave a key visible on a provider change.
            for event in ("<ButtonRelease-1>", "<KeyRelease-space>", "<FocusOut>", "<Leave>", "<Unmap>"):
                eye.bind(event, lambda _: editor.configure(show="•"))
        editor.pack(fill="x", padx=7, ipady=5)
        return row

    def address_changed(self, *args):
        self.key.set("")
        self.model.set("")
        self.combo.configure(values=())

    def edited(self, *args):
        self.generation += 1
        self.test.configure(state="normal", text="获取模型")
        self.message.configure(text="获取模型只查询列表，不会上传代码。")

    def refresh_levels(self, preferred=None):
        if self.name is None:
            return
        allowed = levels(PRESETS[self.name].url, self.model.get())
        labels = [LEVELS[level] for level in allowed]
        old = self.strength.get() if not preferred else LEVELS.get(preferred)
        self.allowed = allowed
        self.strength.configure(values=labels)
        self.strength.set(old if old in labels else labels[0])
        self.describe_effort()
        if self.name == CODEX:
            self.remember.set(profiles.fast_enabled(self.model.get()))
            if self.model.get() not in FAST_MODELS:
                self.memory.pack_forget()
            elif self.effort_row.winfo_manager():
                self.memory.pack(fill="x", pady=(8, 0))

    def describe_effort(self, event=None):
        effort = self.allowed[max(0, self.strength.current())]
        if effort == "default":
            hint = "由服务商决定"
        elif effort in ("none", "low"):
            hint = "优先响应速度"
        elif effort == "medium":
            hint = "兼顾速度和细节"
        else:
            hint = "深入思考，耗时较长"
        self.effort_hint.configure(text=hint)

    def choose(self, name):
        if self.name == name:
            return
        self.name = name
        self.provider.set(name)
        self.key_entry.configure(show="•")
        r = self.reader
        for row in (self.url_row, self.key_row, self.model_row, self.effort_row, self.memory, self.key_link):
            row.pack_forget()
        preset = PRESETS[name]
        selected = r.service if profiles.identify(r.service) == name else None
        self.url.set(selected[0] if selected else preset.url)
        self.saved = False
        self.remember.set(False)
        current, level = profiles.speed(name, selected)
        if profiles.identify(r.service) == name:
            current, level = r.model_name, r.effort
        hints = {CODEX: "使用本机 Codex CLI 的登录状态",
                 DEEPSEEK: "DeepSeek 官方接口  ·  api.deepseek.com",
                 QWEN: "阿里云百炼  ·  北京  ·  dashscope.aliyuncs.com",
                 LOCAL: "localhost:11434  ·  启动 Ollama 后获取模型",
                 CUSTOM: "兼容 Chat Completions。输入密钥前请核对域名。"}
        self.info.configure(text=hints[name])
        space = (12, 0)
        if name == CODEX:
            self.test.pack_forget()
            self.message.configure(text="仅用于代码注释，不影响翻译或 Codex 全局设置。")
        else:
            self.test.pack(side="right", before=self.model_field, padx=(8, 0))
        if name == CUSTOM:
            self.url_row.pack(fill="x", pady=space)
        self.combo.configure(state="readonly" if name == CODEX else "normal", values=preset.models)
        self.model.set(current)
        self.model_row.pack(fill="x", pady=space)
        if preset.key_page:
            self.key_link.pack(side="right")
        if name in KEY_PROVIDERS or name == CUSTOM:
            secret = ""
            failed = False
            if name != CUSTOM:
                try:
                    secret = profiles.remembered_key(name)
                    self.saved = bool(secret)
                except OSError:
                    failed = True
            self.key_row.pack(fill="x", pady=space)
            self.key.set(selected[2] if selected else secret)
            if failed:
                self.message.configure(text="无法读取已保存的密钥，请重新输入。")
            self.key_entry.focus_set()
        self.refresh_levels(level)
        self.effort_row.pack(fill="x", pady=space)
        if name == CODEX and current in FAST_MODELS:
            self.memory_label.configure(text="Fast 加速")
            self.memory_hint.configure(text="会消耗更多 Codex 额度")
            self.memory.pack(fill="x", pady=(8, 0))
        elif name in REMEMBERABLE:
            self.memory_label.configure(text="记住本机模型" if name == LOCAL else "记住模型和密钥")
            self.memory_hint.configure(text="" if name == LOCAL else "密钥存入 Windows 凭据管理器")
            self.remember.set(self.saved or (name == LOCAL and selected is not None))
            self.memory.pack(fill="x", pady=(8, 0))
        if name == CUSTOM:
            self.message.configure(text="支持基础地址或完整接口，密钥仅在本次运行中使用。")
        if name == LOCAL:
            self.combo.focus_set()

    def validate(self, catalog: bool = False) -> profiles.Service:
        model = "catalog" if catalog else self.model.get()
        return profiles.selected_service(self.name, self.url.get(), model, self.key.get())

    def check(self):
        try:
            url, _, key = self.validate(catalog=True)
        except ValueError as exc:
            self.message.configure(text=str(exc))
            return
        self.generation += 1
        serial = self.generation
        self.test.configure(state="disabled", text="查询中…")
        self.message.configure(text="正在查询服务商的模型列表…")
        def worker():
            try:
                data = profiles.list_models(url, key)
            except (RuntimeError, ValueError) as exc:
                data = str(exc)
            except Exception:
                data = "未能查询模型，请检查服务地址。"
            self.responses.put((serial, data))
        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        while not self.responses.empty():
            serial, data = self.responses.get_nowait()
            if serial != self.generation:
                continue
            self.test.configure(state="normal", text="获取模型")
            if isinstance(data, list):
                self.combo.configure(values=data)
                if self.model.get() not in data:
                    self.model.set(data[0])
                self.message.configure(text=f"已获取 {len(data)} 个模型，请选择支持对话的模型。")
            else:
                self.message.configure(text=data)
        self.win.after(100, self.poll)

    def accept(self):
        try:
            service = None if self.name == CODEX else self.validate()
            effort = self.allowed[max(0, self.strength.current())]
            model = self.model.get().strip()
            profiles.store_profile(self.name, service, self.remember.get(), self.saved)
            profiles.save_speed(self.name, model, effort, self.remember.get() if self.name == CODEX else False)
        except ValueError as exc:
            self.message.configure(text=str(exc))
            return
        except OSError:
            self.message.configure(text="无法保存配置，请检查 Windows 凭据管理器与当前用户权限。")
            return
        r = self.reader
        r.service = service
        r.model_name, r.effort = model, effort
        r.sync_hud()
        r.notes_cache.clear()
        self.close()
        r.view(r.viewing)
        r.status.configure(text=f"{model}  ·  思考强度 {LEVELS[effort]}")

    def close(self, event=None):
        self.reader.settings = None
        self.key.set("")
        self.win.destroy()
