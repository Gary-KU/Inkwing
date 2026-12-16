"""Tk model settings. Network requests occur only on explicit catalog queries."""

import os
import queue
import threading
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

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
from crow_overlay_app.ui.controls import Button, Segmented, surface
from crow_overlay_app.ui.drawing import AA, draw_icon
from crow_overlay_app.ui.theme import dpi_scale, px, tk_font, tokens


class Settings:
    """Provider controls share one segmented selector and an inset form."""

    def __init__(self, reader):
        self.reader = reader
        self.win = win = tk.Toplevel(reader.root, class_="CrowModels")
        reader.settings = win
        self.theme = t = tokens(reader.theme)
        self.scale = dpi_scale(reader.root)
        self.generation = 0
        self.responses = queue.Queue()
        self.name = None
        self.saved = False
        self.key = tk.StringVar(win)
        self.url = tk.StringVar(win)
        self.model = tk.StringVar(win)
        self.remember = tk.BooleanVar(win, value=False)
        self.rows = []
        win.title("模型设置")
        win.transient(reader.root)
        win.resizable(False, False)
        win.configure(bg=t.bg, padx=self.px(t.space.xl), pady=self.px(t.space.lg))
        win.bind("<Map>", self.protect)
        win.bind("<Escape>", self.close)
        win.protocol("WM_DELETE_WINDOW", self.close)
        if getattr(reader, "mark", None):
            win.iconphoto(False, reader.mark)
        self.provider = Segmented(
            win,
            tuple(PRESETS),
            profiles.identify(reader.service),
            self.choose,
            t,
            width=t.size.form_width,
            height=t.size.button_height,
        )
        self.provider.pack()
        self.setup_style()
        self.form = surface(
            win,
            t.paper,
            t.radius.card,
            border=t.line,
            specular=t.specular,
            fill="x",
            pady=(self.px(t.space.lg), self.px(t.space.sm)),
        )
        self.url_row = self.entry("接口地址", self.url)
        self.model_row, content = self.row("模型")
        self.test = self.button(content, "获取模型", self.check, accent=True)
        self.combo = ttk.Combobox(
            content,
            textvariable=self.model,
            width=9,
            height=9,
            font=self.text_font(t.type.body),
            style="Model.TCombobox",
            justify="right",
            exportselection=False,
        )
        self.combo.pack(fill="x", expand=True, side="left")
        self.key_row = self.entry("API Key", self.key, masked=True)
        self.effort_row, content = self.row("思考强度")
        self.strength = Segmented(
            content,
            ("",),
            "",
            self.describe_effort,
            t,
            width=t.size.form_width - t.size.form_label - 42,
        )
        self.strength.pack(side="right")
        self.memory, content = self.row("")
        self.memory_label = self.memory.caption
        self.toggle = self.button(content, "", self.toggle_memory)
        self.toggle.configure(switch=False)
        self.toggle.pack(side="right")
        self.memory_label.configure(cursor="hand2")
        self.memory_label.bind("<Button-1>", self.toggle.invoke)
        self.memory_hint = self.label(content, "", t.type.caption, t.mute)
        self.memory_hint.pack(side="right", padx=(0, self.px(t.space.sm)))
        self.footnotes()
        self.url.trace_add("write", self.address_changed)
        self.key.trace_add("write", self.edited)
        self.model.trace_add("write", lambda *_: self.refresh_levels())
        self.remember.trace_add(
            "write", lambda *_: self.toggle.configure(switch=self.remember.get())
        )
        self.choose(profiles.identify(reader.service))
        win32.titlebar(win, t.dark, t.bg, transient=True)
        win.after(100, self.poll)

    def px(self, value: float) -> int:
        return px(value, self.scale)

    def text_font(self, size: int):
        return tk_font(size, scale=self.scale)

    def label(self, parent, text: str, size: int, ink: str) -> tk.Label:
        return tk.Label(
            parent,
            text=text,
            fg=ink,
            bg=parent["bg"],
            bd=0,
            anchor="w",
            justify="left",
            padx=0,
            pady=0,
            font=self.text_font(size),
        )

    def button(self, parent, text, command, *, accent=False, primary=False, width=0) -> Button:
        t = self.theme
        return Button(
            parent,
            text,
            command,
            color=t.primary if primary else parent["bg"],
            ink=t.on_primary if primary else t.accent if accent else t.ink,
            hover=t.pressed if primary else t.hover,
            dim=t.disabled,
            size=t.type.body if primary else t.type.small,
            bold=primary,
            height=t.size.button_height,
            radius=t.radius.button,
            min_width=width,
            pad=t.space.sm if text else t.space.xs,
            theme=t,
        )

    def footnotes(self) -> None:
        t = self.theme
        footer = tk.Frame(self.win, bg=t.bg)
        footer.pack(fill="x", padx=self.px(t.space.sm))
        self.info = self.label(footer, "", t.type.caption, t.mute)
        self.info.pack(anchor="w")
        self.message = self.label(footer, "", t.type.caption, t.mute)
        self.message.configure(wraplength=self.px(t.size.form_width - 2 * t.space.sm))
        self.message.pack(anchor="w", pady=(self.px(t.space.xs), 0))
        actions = tk.Frame(self.win, bg=t.bg)
        actions.pack(fill="x", pady=(self.px(t.space.lg), 0))
        self.apply = self.button(actions, "应用设置", self.accept, primary=True, width=108)
        self.apply.pack(side="right")
        cancel = self.button(actions, "取消", self.close, width=72)
        cancel.configure(bg=t.well)
        cancel.pack(side="right", padx=self.px(t.space.sm))
        self.key_link = self.button(actions, "申请密钥 ↗", self.open_keys, accent=True)

    def row(self, title: str) -> tuple[tk.Frame, tk.Frame]:
        t = self.theme
        row = tk.Frame(self.form, bg=t.paper, height=self.px(t.size.form_row))
        row.pack_propagate(False)
        row.rule = tk.Frame(row, bg=t.line, height=1)
        row.caption = self.label(row, title, t.type.body, t.ink)
        row.caption.place(x=self.px(t.space.md), rely=0.5, anchor="w")
        content = tk.Frame(row, bg=t.paper)
        content.pack(
            fill="both", expand=True, padx=(self.px(t.size.form_label), self.px(t.space.sm))
        )
        self.rows.append(row)
        return row, content

    def layout_rows(self) -> None:
        """Only visible rows own separators. Credentials stay masked on provider changes."""
        t = self.theme
        rows = []
        if self.name == CUSTOM:
            rows.append(self.url_row)
        rows.append(self.model_row)
        if self.name in KEY_PROVIDERS or self.name == CUSTOM:
            rows.append(self.key_row)
        rows.append(self.effort_row)
        if self.name in REMEMBERABLE or self.name == CODEX and self.model.get() in FAST_MODELS:
            rows.append(self.memory)
        for row in self.rows:
            row.pack_forget()
            row.rule.place_forget()
        for index, row in enumerate(rows):
            row.pack(fill="x")
            if index:
                pad = self.px(t.space.md)
                row.rule.place(x=pad, y=0, relwidth=1, width=-2 * pad)
                row.rule.lift()

    def setup_style(self) -> None:
        """Keep the arrow alive for the lifetime of the Tcl style."""
        t = self.theme
        style = ttk.Style(self.win)
        for key, value in (
            ("background", t.paper),
            ("foreground", t.ink),
            ("selectBackground", t.primary),
            ("selectForeground", t.on_primary),
            ("font", self.text_font(t.type.body)),
        ):
            self.win.option_add(f"*CrowModels*TCombobox*Listbox.{key}", value)
        size = self.px(t.size.icon)
        image = Image.new("RGBA", (size * AA, size * AA))
        draw_icon(ImageDraw.Draw(image), "chevron-down", 0, 0, t.mute, size=size * AA)
        image = image.resize((size, size), Image.Resampling.LANCZOS)
        arrow = f"Crow{size}.downarrow"
        root = self.reader.root
        if not hasattr(root, "model_arrows"):
            root.model_arrows = {}
        if arrow not in style.element_names():
            root.model_arrows[arrow] = ImageTk.PhotoImage(image, master=root)
            style.element_create(arrow, "image", root.model_arrows[arrow])
        else:
            root.model_arrows[arrow].paste(image)
        name = "Model.TCombobox"
        style.layout(
            name,
            [
                (arrow, {"side": "right", "sticky": ""}),
                (
                    "Combobox.field",
                    {
                        "sticky": "nswe",
                        "children": [
                            (
                                "Combobox.padding",
                                {
                                    "sticky": "nswe",
                                    "children": [("Combobox.textarea", {"sticky": "nswe"})],
                                },
                            )
                        ],
                    },
                ),
            ],
        )
        style.configure(
            name,
            padding=(self.px(t.space.xs), self.px(2)),
            foreground=t.ink,
            insertcolor=t.accent,
            selectbackground=t.primary,
            selectforeground=t.on_primary,
        )
        for key in ("fieldbackground", "bordercolor", "background", "lightcolor", "darkcolor"):
            style.map(name, **{key: [("!disabled", t.paper)]})
        style.map(
            name,
            foreground=[("readonly", "focus", t.accent), ("readonly", t.ink)],
            selectbackground=[("readonly", t.paper)],
            selectforeground=[("readonly", t.ink)],
        )

    def entry(self, name, variable, masked=False):
        t = self.theme
        row, content = self.row(name)
        editor = tk.Entry(
            content,
            textvariable=variable,
            relief="flat",
            show="•" if masked else "",
            bg=t.paper,
            fg=t.ink,
            insertbackground=t.accent,
            font=self.text_font(t.type.body),
            width=8,
            bd=0,
            highlightthickness=0,
            justify="right",
            exportselection=not masked,
        )
        if masked:
            self.key_entry = editor
            eye = Button(
                content,
                "",
                lambda: None,
                icon="eye",
                color=t.paper,
                ink=t.mute,
                dim=t.disabled,
                hover=t.hover,
                height=t.size.segment_height,
                pad=t.space.xs,
                theme=t,
            )
            eye.pack(side="right")
            # Override Button's space binding so the key is visible only while held.
            eye.bind("<ButtonPress-1>", lambda _: editor.configure(show=""), add="+")
            eye.bind("<KeyPress-space>", lambda _: editor.configure(show=""))
            for event in (
                "<ButtonRelease-1>",
                "<KeyRelease-space>",
                "<FocusOut>",
                "<Leave>",
                "<Unmap>",
            ):
                eye.bind(event, lambda _: editor.configure(show="•"), add="+")
        editor.pack(side="left", fill="x", expand=True, padx=self.px(t.space.xs))
        return row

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

    def address_changed(self, *args):
        self.key.set("")
        self.model.set("")
        self.combo.configure(values=())

    def edited(self, *args):
        self.generation += 1
        self.test.configure(state="normal", text="获取模型")
        self.message.configure(text="获取模型只查询列表，不会上传代码。")

    def toggle_memory(self) -> None:
        self.remember.set(not self.remember.get())

    def refresh_levels(self, preferred=None):
        if self.name is None:
            return
        self.allowed = levels(PRESETS[self.name].url, self.model.get())
        labels = [LEVELS[level] for level in self.allowed]
        old = self.strength.get() if not preferred else LEVELS.get(preferred)
        self.strength.set_values(labels, old)
        if self.name == CODEX:
            self.remember.set(profiles.fast_enabled(self.model.get()))
            self.layout_rows()

    def describe_effort(self, selected: str) -> None:
        effort = self.allowed[self.strength.current()]
        self.message.configure(
            text={
                "default": "由服务商决定思考强度。",
                "none": "关闭额外思考，优先响应速度。",
                "low": "低强度思考，优先响应速度。",
                "medium": "中等强度，兼顾速度和细节。",
            }.get(effort, "深入思考可能需要更长时间。")
        )

    def choose(self, name: str) -> None:
        if self.name == name:
            return
        self.name = name
        self.provider.set(name)
        self.key_entry.configure(show="•")
        self.key_link.pack_forget()
        self.test.pack_forget()
        preset = PRESETS[name]
        active = profiles.identify(self.reader.service) == name
        selected = self.reader.service if active else None
        self.url.set(selected[0] if selected else preset.url)
        self.saved = False
        self.remember.set(False)
        current, level = (
            (self.reader.model_name, self.reader.effort)
            if active
            else profiles.speed(name, selected)
        )
        hints = {
            CODEX: "使用本机 Codex CLI 的登录状态。",
            DEEPSEEK: "DeepSeek 官方接口  ·  api.deepseek.com",
            QWEN: "阿里云百炼  ·  北京  ·  dashscope.aliyuncs.com",
            LOCAL: "localhost:11434  ·  启动 Ollama 后获取模型。",
            CUSTOM: "兼容 Chat Completions。输入密钥前请核对域名。",
        }
        self.info.configure(text=hints[name])
        if name == CODEX:
            self.message.configure(text="仅用于代码注释，不影响翻译或 Codex 全局设置。")
            self.memory_label.configure(text="Fast 加速")
            self.memory_hint.configure(text="会消耗更多 Codex 额度")
        else:
            self.test.pack(side="right", before=self.combo)
            self.memory_label.configure(text="记住模型" if name == LOCAL else "记住密钥")
            self.memory_hint.configure(text="" if name == LOCAL else "密钥存入 Windows 凭据管理器")
        self.combo.configure(state="readonly" if name == CODEX else "normal", values=preset.models)
        self.model.set(current)
        if preset.key_page:
            self.key_link.pack(side="left")
        if name in KEY_PROVIDERS or name == CUSTOM:
            secret = ""
            failed = False
            try:
                secret = profiles.remembered_key(name)
                self.saved = bool(secret)
            except OSError:
                failed = True
            self.key.set(selected[2] if selected else secret)
            if failed:
                self.message.configure(text="无法读取已保存的密钥，请重新输入。")
        self.refresh_levels(level)
        if name in REMEMBERABLE:
            self.remember.set(self.saved or (name == LOCAL and selected is not None))
        if name == CUSTOM:
            self.message.configure(text="支持基础地址或完整接口，密钥仅在本次运行中使用。")
        self.layout_rows()
        if name == LOCAL:
            self.combo.focus_set()
        elif name != CODEX:
            self.key_entry.focus_set()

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
            profiles.save_speed(
                self.name, model, effort, self.remember.get() if self.name == CODEX else False
            )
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
