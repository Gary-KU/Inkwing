"""Choose, test and deploy text translation services independently of the code reader."""

import os
import threading
import time
import tkinter as tk
from collections.abc import Callable
from queue import Empty, SimpleQueue
from tkinter import messagebox, ttk

from inkwing.config.language import ui
from inkwing.platform import win32
from inkwing.translate import custom, deployment, presets, saved
from inkwing.translate import engine as tr
from inkwing.translate.transport import Unavailable
from inkwing.ui.core.controls import Segmented
from inkwing.ui.core.forms import ProviderForm
from inkwing.ui.core.theme import dpi_scale, tokens

SAMPLE = "The file is ready."
_PROVIDER_TABS = {("OpenAI API" if k == custom.OPENAI else k): k for k in custom.KINDS}
_DEFAULT_URL = {
    custom.OLLAMA: custom.OLLAMA_URL,
    custom.OPENAI: "http://127.0.0.1:8080/v1",
    custom.LIBRE: "http://127.0.0.1:5000/translate",
    **custom.SIGNED_ENDPOINTS,
}


def _run(
    action: str, profile: custom.Service | None, results: SimpleQueue, cancel: threading.Event
):
    """Background work receives only a frozen service and plain data. Never bind a Tk object."""
    try:
        if action == "list":
            result = custom.list_models()
        elif action == "download":
            deployment.pull(profile.model, lambda msg: results.put(("progress", msg)), cancel)
            result = ui("已下载并校验模型，可以试译了。")
        else:
            start = time.perf_counter()
            translated = custom.translate(
                profile, SAMPLE, "en", "zh-CN", lambda: not cancel.is_set()
            )
            ms = round((time.perf_counter() - start) * 1000)
            value = " ".join(translated.split())
            result = f"{value[:54]}{'…' if len(value) > 54 else ''}   ·   {ms} ms"
    except InterruptedError:
        return
    except Unavailable as exc:
        results.put(("error", ui(str(exc))))
    except Exception:
        results.put(("error", ui("请求失败，请检查服务和模型设置。")))
    else:
        if not cancel.is_set():
            results.put((action, result))


class TranslatorSettings(ProviderForm):
    """One active destination. A successful test never changes the current translator."""

    def __init__(
        self,
        root: tk.Tk,
        appearance: str,
        *,
        service: custom.Service | None,
        persist: bool,
        selected: bool,
        current_engine: Callable[[], str],
        on_apply: Callable[[custom.Service], None],
        on_close: Callable[[], None],
    ) -> None:
        self.persist = persist
        self.current_engine = current_engine
        self.on_apply = on_apply
        self.on_close = on_close
        self.win = win = tk.Toplevel(root, class_="InkwingTranslatorSettings")
        win.withdraw()
        self.theme = t = tokens(appearance)
        self.scale = dpi_scale(root)
        self.initial = service
        self.name = self.initial.kind if self.initial else custom.OLLAMA
        self.remembered = saved.load() if persist else None
        self.rows = []
        self.url = tk.StringVar(win)
        self.model = tk.StringVar(win)
        self.key = tk.StringVar(win)
        self.app_id = tk.StringVar(win)
        self.style = tk.StringVar(win)
        self.style_labels = {key: ui(preset.label) for key, preset in presets.PRESETS.items()}
        self.remember = tk.BooleanVar(
            win, value=bool(self.initial and self.initial == self.remembered)
        )
        self.cancel = None
        self.timer = None
        self.results = None
        self.loading = False
        self.closed = False
        self.installed = ()
        win.title(ui("墨翎  ·  接入翻译器"))
        win.attributes("-topmost", True)
        win.resizable(False, False)
        win.configure(bg=t.bg, padx=self.px(24), pady=self.px(t.space.lg))
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", self.close)
        self.heading = self.header(win, "engine", ui("接入翻译器…").removesuffix("…"))
        self.provider = Segmented(
            win,
            tuple(_PROVIDER_TABS),
            next(label for label, name in _PROVIDER_TABS.items() if name == self.name),
            lambda label: self.choose(_PROVIDER_TABS[label]),
            t,
            width=t.size.form_width,
            height=t.size.button_height,
        )
        self.provider.pack()
        self.setup_style()
        self.form = self.group(win, padding=6, pady=(self.px(14), self.px(4)))
        self.url_row = self.entry(ui("接口地址"), self.url)
        self.model_row, area = self.row(ui("模型"))
        self.refresh = self.button(
            area, ui("获取本机列表"), lambda: self.start("list"), accent=True
        )
        self.combo = ttk.Combobox(
            area,
            textvariable=self.model,
            font=self.text_font(t.type.body),
            height=8,
            width=11,
            style="Model.TCombobox",
            exportselection=False,
            justify="right",
        )
        self.combo.pack(side="left", fill="x", expand=True)
        self.app_id_row = self.entry(ui("应用 ID"), self.app_id)
        self.key_row = self.entry(ui("API 密钥"), self.key, masked=True)
        self.deploy_row, area = self.row(ui("部署"))
        self.install = self.button(
            area, ui("安装 Ollama ↗"), lambda: self.open_link(deployment.DOWNLOAD_URL), accent=True
        )
        self.install.pack(side="left")
        self.download = self.button(area, ui("下载"), lambda: self.start("download"), accent=True)
        self.download.pack(side="right")
        self.terms = self.button(area, ui("许可 ↗"), lambda: self.open_link(deployment.LICENSE_URL))
        self.terms.pack(side="right")
        self.persist_row, area = self.row(ui("记住配置"))
        self.toggle = self.button(area, "", self.flip)
        self.toggle.pack(side="right")
        self.persist_hint = self.label(area, "", t.type.caption, t.mute)
        self.persist_hint.pack(side="right", padx=self.px(t.space.sm))
        self.hint = self.label(win, "", t.type.small, t.mute)
        self.message = self.label(win, "", t.type.body, t.ink)
        for label in (self.hint, self.message):
            label.configure(wraplength=self.px(t.size.form_width - 2 * t.space.sm))
            label.pack(fill="x", padx=self.px(t.space.sm), pady=(self.px(t.space.sm), 0))
        footer = tk.Frame(win, bg=t.bg)
        footer.pack(fill="x", pady=(self.px(t.space.lg), 0))
        self.test = self.button(footer, ui("试译示例"), lambda: self.start("test"), accent=True)
        self.test.pack(side="left")
        self.preset_picker = tk.Frame(footer, bg=t.bg)
        self.label(self.preset_picker, ui("翻译风格"), t.type.small, t.mute).pack(
            side="left", padx=(0, self.px(t.space.xs)),
        )
        self.style_choice = ttk.Combobox(
            self.preset_picker, textvariable=self.style, values=tuple(self.style_labels.values()),
            state="readonly", font=self.text_font(t.type.small), width=10, style="Model.TCombobox",
        )
        self.style_choice.pack(side="left")
        self.apply = self.button(
            footer,
            ui("使用并重译") if selected else ui("使用翻译器"),
            self.accept,
            primary=True,
            width=114,
        )
        self.apply.pack(side="right")
        self.cancel_button = self.button(footer, ui("取消"), self.cancel_or_close, width=78)
        self.cancel_button.configure(bg=t.well)
        self.cancel_button.pack(side="right", padx=self.px(t.space.sm))
        self.url.trace_add("write", self.address_changed)
        self.model.trace_add("write", self.edited)
        self.key.trace_add("write", self.edited)
        self.app_id.trace_add("write", self.edited)
        self.choose(self.name)
        win32.titlebar(win, t.dark, t.bg, transient=True)
        win.deiconify()
        win.lift()
        win.focus_force()

    def open_link(self, url):
        try:
            os.startfile(url)
        except OSError:
            self.message.configure(text=ui("请在浏览器打开 {0}", url))

    def flip(self):
        self.remember.set(not self.remember.get())
        self.memory_hint()

    def memory_hint(self):
        keep = self.remember.get()
        self.toggle.configure(switch=keep)
        note = (
            ui("保存在 Windows 凭据管理器")
            if keep
            else ui("应用时清除已记住的配置")
            if self.remembered
            else ui("仅本次运行有效")
        )
        self.persist_hint.configure(text=note)

    def choose(self, name):
        self.abort()
        self.loading = True
        self.name = name
        local = name == custom.OLLAMA
        existing = self.initial if self.initial and self.initial.kind == name else None
        remembered = saved.load(name) if self.persist else None
        if not isinstance(remembered, custom.Service) or remembered.kind != name:
            remembered = None
        if remembered is None and self.remembered and self.remembered.kind == name:
            remembered = self.remembered
        existing = existing or remembered
        self.url.set(existing.url if existing else _DEFAULT_URL[name])
        self.model.set(existing.model if existing else custom.GEMMA_MODELS[0] if local else "")
        self.app_id.set(existing.app_id if existing else "")
        self.key.set(existing.key if existing else "")
        self.style.set(self.style_labels.get(existing.preset if existing else "", self.style_labels["general"]))
        self.mask_key()
        self.remember.set(bool(existing and existing == remembered))
        self.memory_hint()
        self.refresh.pack_forget()
        self.combo.configure(values=self.options() if local else ())
        if local:
            self.refresh.pack(side="right")
            rows = [self.model_row, self.deploy_row]
        elif name in custom.SIGNED_ENDPOINTS:
            rows = [self.app_id_row, self.key_row]
        else:
            rows = [self.url_row]
            if name == custom.OPENAI:
                rows.append(self.model_row)
            rows.append(self.key_row)
        if name in custom.LLM_KINDS:
            self.preset_picker.pack(side="left", after=self.test, padx=self.px(self.theme.space.sm))
        else:
            self.preset_picker.pack_forget()
        self.show_rows([*rows, self.persist_row])
        self.loading = False
        self.edited()
        self.fit_provider(self.hint)

    def options(self):
        return tuple(dict.fromkeys((*self.installed, *custom.GEMMA_MODELS)))

    def address_changed(self, *_):
        if not self.loading:
            self.key.set("")
            self.edited()

    def edited(self, *_):
        if self.loading or self.closed:
            return
        self.abort()
        name = self.model.get().strip()
        if self.name == custom.OLLAMA:
            size = deployment.MODELS.get(name)
            present = name in self.installed
            self.download.configure(
                text=ui("已安装") if present else ui("下载 {0}", size) if size else ui("自行安装"),
                state="normal" if size and not present else "disabled",
            )
            self.hint.configure(
                text=ui("选区文字只发给本机 Ollama。下载模型需要联网。")
                + "\n" + ui("建议选用非思考、低延迟模型。")
            )
        elif self.name in custom.SIGNED_ENDPOINTS:
            self.hint.configure(text=ui(
                "填写服务商控制台的应用 ID 和密钥。选区文字只发往官方接口，费用以服务商为准。"
            ))
        elif self.name == custom.OPENAI:
            self.hint.configure(
                text=ui("填写模型与接口地址。密钥可选，文字只发往指定接口。")
                + "\n" + ui("建议选用非思考、低延迟模型。")
            )
        else:
            self.hint.configure(text=ui(
                "{0}，密钥可选。\n选区文字只发往指定接口，费用以服务商为准。",
                ui("填写 /translate 服务地址"),
            ))
        self.message.configure(text=ui("试译只发送示例英文「{0}」", SAMPLE), fg=self.theme.mute)

    def profile(self):
        selected = next((key for key, label in self.style_labels.items() if label == self.style.get()), "")
        return custom.service(
            self.name, self.url.get(), self.model.get(), self.key.get(), self.app_id.get(),
            selected if self.name in custom.LLM_KINDS else "",
        )

    def start(self, action):
        if self.closed or self.cancel is not None:
            return
        try:
            profile = None if action == "list" else self.profile()
        except ValueError as exc:
            self.message.configure(text=ui(str(exc)), fg=self.theme.danger)
            return
        if action == "download":
            size = deployment.MODELS.get(profile.model)
            if not size or not messagebox.askokcancel(
                ui("下载本地模型"),
                ui(
                    "将通过 Ollama 下载 {0}（约 {1}），保存在 Ollama 模型目录。请先阅读并接受 Gemma 使用条款。",
                    profile.model,
                    size,
                ),
                parent=self.win,
            ):
                return
            # The modal confirmation runs a nested event loop. A hotkey may have
            # closed the dialog and started another selection in the meantime.
            if self.closed:
                return
        self.cancel = threading.Event()
        self.results = SimpleQueue()
        for widget in (self.test, self.apply, self.refresh, self.download):
            widget.configure(state="disabled")
        self.cancel_button.configure(text=ui("停止"))
        status = {
            "list": ui("正在读取本机列表…"),
            "test": ui("正在试译示例…"),
            "download": ui("正在连接本机 Ollama…"),
        }
        self.message.configure(text=status[action], fg=self.theme.accent)
        threading.Thread(
            target=_run,
            args=(action, profile, self.results, self.cancel),
            daemon=True,
            name="translator-settings",
        ).start()
        self.timer = self.win.after(80, self.poll)

    def poll(self):
        self.timer = None
        while self.cancel is not None:
            try:
                kind, payload = self.results.get_nowait()
            except Empty:
                self.timer = self.win.after(80, self.poll)
                return
            if kind == "progress":
                self.message.configure(text=payload)
                continue
            self.abort()
            if kind == "list":
                self.installed = tuple(payload)
                if self.installed and self.model.get() not in self.installed:
                    self.model.set(self.installed[0])
                payload = (
                    ui("已找到 {0} 个本机模型。", len(self.installed))
                    if self.installed
                    else ui("没有已安装的模型，可从 TranslateGemma 4B 开始。")
                )
            elif kind == "download":
                self.installed = tuple(dict.fromkeys((*self.installed, self.model.get().strip())))
            if self.name == custom.OLLAMA:
                self.combo.configure(values=self.options())
            self.edited()
            self.message.configure(
                text=payload, fg=self.theme.danger if kind == "error" else self.theme.accent
            )
            return

    def abort(self):
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        if self.cancel is not None:
            self.cancel.set()
            self.results = None
            self.cancel = None
            self.cancel_button.configure(text=ui("取消"))
            for widget in (self.test, self.apply, self.refresh):
                widget.configure(state="normal")

    def cancel_or_close(self):
        if self.cancel is None:
            self.close()
        else:
            self.edited()
            self.message.configure(text=ui("已停止等待。已发出的请求可能仍在服务端处理。"))

    def _persist(self, profile: custom.Service) -> None:
        previous = self.current_engine()
        tr.save_engine(tr.CUSTOM)
        try:
            saved.select(profile, self.remember.get())
        except (OSError, ValueError):
            if previous != tr.CUSTOM:
                try:
                    tr.save_engine(previous)
                except OSError:
                    raise ValueError(ui("保存失败，无法恢复原引擎，请重新选择翻译引擎。")) from None
            raise

    def present(self) -> None:
        self.win.lift()
        self.win.focus_force()

    def accept(self) -> None:
        if self.closed:
            return
        try:
            profile = self.profile()
            if self.persist:
                self._persist(profile)
        except ValueError as exc:
            self.message.configure(text=ui(str(exc)), fg=self.theme.danger)
            return
        except OSError:
            self.message.configure(
                text=ui("无法保存设置，请检查 Windows 凭据和用户权限。"), fg=self.theme.danger
            )
            return
        self.close()
        self.on_apply(profile)

    def close(self, event=None):
        if self.closed:
            return
        self.closed = True
        self.abort()
        self.key.set("")
        self.app_id.set("")
        self.initial = self.remembered = None
        self.on_close()
        self.win.destroy()
