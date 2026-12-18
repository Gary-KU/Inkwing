"""Code reader settings. Fetch model lists on demand outside the Tk thread."""

import os
import queue
import threading
import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

from crow_overlay_app.code_reader import profiles
from crow_overlay_app.config.language import effort_title, model_title, ui
from crow_overlay_app.config.providers import (
    CLI_DEFAULT,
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
from crow_overlay_app.ui.core.controls import Segmented
from crow_overlay_app.ui.core.forms import ProviderForm
from crow_overlay_app.ui.core.theme import dpi_scale, tokens

if TYPE_CHECKING:
    from crow_overlay_app.ui.reader.window import CodeReaderWindow


class ReaderSettings(ProviderForm):
    """Provider controls share one segmented selector and an inset form."""

    def __init__(self, reader: "CodeReaderWindow") -> None:
        self.reader = reader
        self.win = win = tk.Toplevel(reader.root, class_="InkwingReaderSettings")
        win.withdraw()
        reader.settings = win
        self.theme = style_tokens = tokens(reader.theme)
        self.scale = dpi_scale(reader.root)
        self.generation = 0
        self.responses: queue.Queue[tuple[int, str | list[str]]] = queue.Queue()
        self.name = None
        self.saved = False
        self.key = tk.StringVar(win)
        self.url = tk.StringVar(win)
        self.model = tk.StringVar(win)
        self.remember = tk.BooleanVar(win, value=False)
        self.rows = []
        win.title(ui("模型设置"))
        win.transient(reader.root)
        win.resizable(False, False)
        win.configure(
            bg=style_tokens.bg,
            padx=self.px(24),
            pady=self.px(style_tokens.space.lg),
        )
        win.bind("<Escape>", self.close)
        win.protocol("WM_DELETE_WINDOW", self.close)
        if getattr(reader, "mark", None):
            win.iconphoto(False, reader.mark)
        self.heading = self.header(win, "model", ui("模型设置…").removesuffix("…"))
        self.provider = Segmented(
            win,
            tuple(PRESETS),
            profiles.identify(reader.service),
            self.choose,
            style_tokens,
            width=style_tokens.size.form_width,
            height=style_tokens.size.button_height,
        )
        self.provider.pack()
        self.setup_style()
        self.form = self.group(win, padding=6, pady=(self.px(14), self.px(4)))
        self.url_row = self.entry(ui("接口地址"), self.url)
        self.model_row, content = self.row(ui("模型"))
        self.test = self.button(content, ui("获取模型"), self.check, accent=True)
        self.combo = ttk.Combobox(
            content,
            textvariable=self.model,
            width=9,
            height=9,
            font=self.text_font(style_tokens.type.body),
            style="Model.TCombobox",
            justify="right",
            exportselection=False,
        )
        self.combo.pack(fill="x", expand=True, side="left")
        self.key_row = self.entry(ui("API 密钥"), self.key, masked=True)
        self.effort_row, content = self.row(ui("思考强度"))
        self.strength = Segmented(
            content,
            ("",),
            "",
            self.describe_effort,
            style_tokens,
            width=style_tokens.size.form_width - style_tokens.size.form_label - 42,
        )
        self.strength.pack(side="right")
        self.memory, content = self.row("")
        self.memory_label = self.memory.caption
        self.toggle = self.button(content, "", self.toggle_memory)
        self.toggle.configure(switch=False)
        self.toggle.pack(side="right")
        self.memory_label.configure(cursor="hand2")
        self.memory_label.bind("<Button-1>", self.toggle.invoke)
        self.memory_hint = self.label(content, "", style_tokens.type.caption, style_tokens.mute)
        self.memory_hint.pack(side="right", padx=(0, self.px(style_tokens.space.sm)))
        self.footnotes()
        self.url.trace_add("write", self.address_changed)
        self.key.trace_add("write", self.edited)
        self.model.trace_add("write", lambda *_: self.refresh_levels())
        self.remember.trace_add(
            "write", lambda *_: self.toggle.configure(switch=self.remember.get())
        )
        self.choose(profiles.identify(reader.service))
        win32.titlebar(win, style_tokens.dark, style_tokens.bg, transient=True)
        win.deiconify()
        win.after(100, self.poll)

    def footnotes(self) -> None:
        """Add service hints, status feedback, and the apply and cancel buttons."""
        style_tokens = self.theme
        footer = tk.Frame(self.win, bg=style_tokens.bg)
        footer.pack(fill="x", padx=self.px(style_tokens.space.sm))
        self.info = self.label(footer, "", style_tokens.type.caption, style_tokens.mute)
        self.info.configure(wraplength=self.px(style_tokens.size.form_width - 16))
        self.info.pack(anchor="w", pady=(self.px(8), 0))
        self.message = self.label(footer, "", style_tokens.type.caption, style_tokens.mute)
        self.message.configure(
            wraplength=self.px(style_tokens.size.form_width - 2 * style_tokens.space.sm)
        )
        self.message.pack(anchor="w", pady=(self.px(4), 0))
        actions = tk.Frame(self.win, bg=style_tokens.bg)
        actions.pack(fill="x", pady=(self.px(style_tokens.space.lg), 0))
        self.apply = self.button(actions, ui("应用设置"), self.accept, primary=True, width=108)
        self.apply.pack(side="right")
        cancel = self.button(actions, ui("取消"), self.close, width=72)
        cancel.configure(bg=style_tokens.well)
        cancel.pack(side="right", padx=self.px(style_tokens.space.sm))
        self.key_link = self.button(actions, ui("申请密钥 ↗"), self.open_keys, accent=True)

    def layout_rows(self) -> None:
        """Only visible rows own separators. Credentials stay masked on provider changes."""
        rows = []
        if self.name == CUSTOM:
            rows.append(self.url_row)
        rows.append(self.model_row)
        if self.name in KEY_PROVIDERS or self.name == CUSTOM:
            rows.append(self.key_row)
        rows.append(self.effort_row)
        if self.name in REMEMBERABLE or self.name == CODEX and self.model.get() in FAST_MODELS:
            rows.append(self.memory)
        self.show_rows(rows)
        self.fit_provider(self.info)

    def open_keys(self) -> None:
        """Open only the key-management page associated with the selected preset."""
        page = PRESETS[self.name].key_page
        if not page:
            return
        try:
            os.startfile(page)
        except OSError:
            self.message.configure(text=ui("请在浏览器打开 {0}", page))

    def address_changed(self, *_args: str) -> None:
        """Clear endpoint-specific credentials and models immediately."""
        self.key.set("")
        self.model.set("")
        self.combo.configure(values=())

    def edited(self, *_args: str) -> None:
        """Invalidate in-flight catalog results after a credential change."""
        self.generation += 1
        self.test.configure(state="normal", text=ui("获取模型"))
        self.message.configure(text=ui("获取模型只查询列表，不会上传代码。"))

    def toggle_memory(self) -> None:
        """Toggle credential storage or the separate Codex Fast preference."""
        self.remember.set(not self.remember.get())

    def refresh_levels(self, preferred: str | None = None) -> None:
        """Rebuild the effort choices and restore model-specific Fast consent."""
        if self.name is None:
            return
        self.allowed = levels(PRESETS[self.name].url, self.model.get())
        labels = [LEVELS[level] for level in self.allowed]
        old = self.strength.get() if not preferred else LEVELS.get(preferred)
        self.strength.set_values(labels, old)
        if self.name == CODEX:
            self.remember.set(profiles.fast_enabled(self.model.get()))
            if not self._choosing:
                self.layout_rows()

    def describe_effort(self, selected: str) -> None:
        effort = self.allowed[self.strength.current()]
        self.message.configure(
            text={
                "default": ui("由服务商决定思考强度。"),
                "none": ui("关闭额外思考，优先响应速度。"),
                "low": ui("低强度思考，优先响应速度。"),
                "medium": ui("中等强度，兼顾速度和细节。"),
            }.get(effort, ui("深入思考可能需要更长时间。"))
        )

    def choose(self, name: str) -> None:
        """Display the selected provider without applying it or contacting its API."""
        if self.name == name:
            return
        # Model traces may run while the provider labels and action buttons are changing.
        self._choosing = True
        self.name = name
        self.provider.set(name)
        self.mask_key()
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
            CODEX: ui("使用本机 Codex CLI 的登录状态。"),
            DEEPSEEK: ui("DeepSeek 官方接口  ·  api.deepseek.com"),
            QWEN: ui("阿里云百炼  ·  北京  ·  dashscope.aliyuncs.com"),
            LOCAL: ui("localhost:11434  ·  启动 Ollama 后获取模型。"),
            CUSTOM: ui("兼容 Chat Completions。输入密钥前请核对域名。"),
        }
        self.info.configure(text=hints[name])
        if name == CODEX:
            self.message.configure(text=ui("仅用于代码注释，不影响翻译或 Codex 全局设置。"))
            self.memory_label.configure(text=ui("Fast 加速"))
            self.memory_hint.configure(text=ui("会消耗更多 Codex 额度"))
        else:
            self.test.pack(side="right", before=self.combo)
            self.memory_label.configure(text=ui("记住模型") if name == LOCAL else ui("记住密钥"))
            self.memory_hint.configure(
                text="" if name == LOCAL else ui("密钥存入 Windows 凭据管理器")
            )
        self.combo.configure(
            state="readonly" if name == CODEX else "normal",
            values=tuple(map(model_title, preset.models)),
        )
        self.model.set(model_title(current) if name == CODEX else current)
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
                self.message.configure(text=ui("无法读取已保存的密钥，请重新输入。"))
        self.refresh_levels(level)
        if name in REMEMBERABLE:
            self.remember.set(self.saved or (name == LOCAL and selected is not None))
        if name == CUSTOM:
            self.message.configure(text=ui("支持基础地址或完整接口，密钥仅在本次运行中使用。"))
        self._choosing = False
        self.layout_rows()
        if name == LOCAL:
            self.combo.focus_set()
        elif name != CODEX:
            self.key_entry.focus_set()

    def validate(self, catalog: bool = False) -> profiles.Service:
        """Validate the endpoint and key before fetching a catalog or applying a model."""
        model = "catalog" if catalog else self.model.get()
        return profiles.selected_service(self.name, self.url.get(), model, self.key.get())

    def check(self) -> None:
        """Query model IDs in the background using a snapshot of the current inputs."""
        try:
            url, _, key = self.validate(catalog=True)
        except ValueError as exc:
            self.message.configure(text=str(exc))
            return
        self.generation += 1
        serial = self.generation
        self.test.configure(state="disabled", text=ui("查询中…"))
        self.message.configure(text=ui("正在查询服务商的模型列表…"))

        def worker() -> None:
            try:
                data = profiles.list_models(url, key)
            except (RuntimeError, ValueError) as exc:
                data = str(exc)
            except Exception:
                data = ui("未能查询模型，请检查服务地址。")
            self.responses.put((serial, data))

        threading.Thread(target=worker, daemon=True).start()

    def poll(self) -> None:
        """Apply only responses for the most recent catalog request on the Tk thread."""
        while not self.responses.empty():
            serial, data = self.responses.get_nowait()
            if serial != self.generation:
                continue
            self.test.configure(state="normal", text=ui("获取模型"))
            if isinstance(data, list):
                self.combo.configure(values=data)
                if self.model.get() not in data:
                    self.model.set(data[0])
                self.message.configure(
                    text=ui("已获取 {0} 个模型，请选择支持对话的模型。", len(data))
                )
            else:
                self.message.configure(text=data)
        self.win.after(100, self.poll)

    def accept(self) -> None:
        """Validate and save choices before refreshing the reader and its consent state."""
        try:
            service = None if self.name == CODEX else self.validate()
            effort = self.allowed[max(0, self.strength.current())]
            model = self.model.get().strip()
            if self.name == CODEX and model == model_title(CLI_DEFAULT):
                model = CLI_DEFAULT
            profiles.store_profile(self.name, service, self.remember.get(), self.saved)
            profiles.save_speed(
                self.name, model, effort, self.remember.get() if self.name == CODEX else False
            )
        except ValueError as exc:
            self.message.configure(text=str(exc))
            return
        except OSError:
            self.message.configure(
                text=ui("无法保存配置，请检查 Windows 凭据管理器与当前用户权限。")
            )
            return
        reader = self.reader
        reader.service = service
        reader.model_name, reader.effort = model, effort
        reader.sync_hud()
        reader.notes_cache.clear()
        self.close()
        reader.view(reader.viewing)
        reader.status.configure(
            text=ui("{0}  ·  思考强度 {1}", model_title(model), effort_title(effort))
        )

    def close(self, event: tk.Event | None = None) -> None:
        """Clear the transient key and release the reader’s reference to this window."""
        self.reader.settings = None
        self.key.set("")
        self.win.destroy()
