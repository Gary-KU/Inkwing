"""Optional Hunyuan download with a persistent result queue and Tk-thread progress."""

import os
import threading
import tkinter as tk
from collections.abc import Callable
from queue import Empty, SimpleQueue

from inkwing.config.language import ui
from inkwing.platform import win32
from inkwing.translate import refine_pack
from inkwing.translate.transport import Unavailable
from inkwing.ui.core.forms import InsetForm
from inkwing.ui.core.theme import dpi_scale, tokens


def _download(events: SimpleQueue, stop: threading.Event) -> None:
    try:
        refine_pack.install(
            lambda text, percent: events.put((text, percent)), lambda: not stop.is_set()
        )
    except InterruptedError:
        return
    except Unavailable as exc:
        events.put((str(exc), -1))
    except OSError:
        events.put(("无法下载本机模型，请检查网络和磁盘空间", -1))
    else:
        events.put(("", 101))


class RefineSetup(InsetForm):
    """Obtain explicit permission to download the optional weights and local runtime."""

    def __init__(
        self, root: tk.Tk, appearance: str, *,
        on_ready: Callable[[], None], on_close: Callable[[], None],
    ) -> None:
        self.on_ready, self.on_close = on_ready, on_close
        self.win = win = tk.Toplevel(root, class_="InkwingRefineSetup")
        self.theme = theme = tokens(appearance)
        self.scale = dpi_scale(root)
        self.stop: threading.Event | None = None
        self.timer: str | None = None
        self.closed = False
        self.events = SimpleQueue()
        win.withdraw()
        win.title(ui("本机长文精译"))
        win.attributes("-topmost", True)
        win.resizable(False, False)
        win.configure(bg=theme.bg, padx=self.px(20), pady=self.px(18))
        win.bind("<Escape>", self.close)
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.header(win, "spark", ui("本机长文精译"), "Tencent HY-MT 1.5 · 1.8B").pack(fill="x")
        panel = self.group(win, pady=self.px(14))
        for message in (
            "首次下载模型与运行环境约 1.15 GB。下载后，精译文字只在本机处理。",
            "腾讯模型许可不适用于欧盟、英国和韩国。继续下载即表示你已阅读并符合许可。",
        ):
            notice = self.label(panel, ui(message), theme.type.small, theme.ink)
            notice.configure(wraplength=self.px(370))
            notice.pack(fill="x", pady=(0, self.px(6)))
        self.status = self.label(win, "", theme.type.small, theme.mute)
        self.status.configure(wraplength=self.px(375), anchor="w")
        self.status.pack(fill="x")
        bar = tk.Frame(win, bg=theme.bg)
        bar.pack(fill="x", pady=(self.px(12), 0))
        self.button(bar, ui("许可 ↗"), self.license, accent=True).pack(side="left")
        self.button(bar, ui("取消"), self.close, width=68).pack(side="left")
        self.action = self.button(bar, ui("同意并下载"), self.start, primary=True, width=106)
        self.action.pack(side="right")
        win32.titlebar(win, theme.dark, theme.bg, transient=True)
        win.update_idletasks()
        left, top, right, bottom = win32.work_area(*root.winfo_pointerxy())
        x = left + max(0, (right - left - win.winfo_reqwidth()) // 2)
        y = top + max(0, (bottom - top - win.winfo_reqheight()) // 2)
        win.geometry(f"+{x}+{y}")
        win.deiconify()
        self.present()

    def present(self) -> None:
        self.win.lift()
        self.win.focus_force()

    def license(self) -> None:
        try:
            os.startfile(refine_pack.LICENSE_URL)
        except OSError:
            self.status.configure(text=ui("请在浏览器打开 {0}", refine_pack.LICENSE_URL))

    def start(self) -> None:
        if self.closed or self.stop is not None:
            return
        self.stop = threading.Event()
        self.action.configure(state="disabled")
        self.status.configure(text=ui("正在准备本机运行环境…"))
        threading.Thread(target=_download, args=(self.events, self.stop), daemon=True).start()
        self.timer = self.win.after(90, self.poll)

    def poll(self) -> None:
        self.timer = None
        while not self.closed:
            try:
                note, percent = self.events.get_nowait()
            except Empty:
                self.timer = self.win.after(90, self.poll)
                return
            if percent == 101:
                self.close()
                self.on_ready()
                return
            if percent < 0:
                self.stop = None
                self.action.configure(state="normal")
                self.status.configure(text=ui(note), fg=self.theme.danger)
                return
            self.status.configure(text=f"{ui(note)}  {percent}%", fg=self.theme.mute)

    def close(self, _event: tk.Event | None = None) -> None:
        if self.closed:
            return
        self.closed = True
        if self.stop is not None:
            self.stop.set()
        if self.timer is not None:
            self.win.after_cancel(self.timer)
        self.on_close()
        self.win.destroy()
