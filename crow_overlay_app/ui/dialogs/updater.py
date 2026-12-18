"""Daily update notice and manual installer flow, owned by the Tk thread."""

import os
import sys
import tkinter as tk
from collections.abc import Callable
from tkinter import messagebox, ttk
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageTk

from crow_overlay_app import __version__
from crow_overlay_app.config import settings
from crow_overlay_app.config.language import current, ui
from crow_overlay_app.platform import hotkeys, shortcut, win32
from crow_overlay_app.ui.core.drawing import AA, rounded
from crow_overlay_app.ui.core.forms import InsetForm
from crow_overlay_app.ui.core.theme import dpi_scale, px, theme_name, tk_font, tokens
from crow_overlay_app.ui.core.toolbar_art import card_icon, mascot
from crow_overlay_app.updates import jobs, release


if TYPE_CHECKING:
    from crow_overlay_app.ui.host import AppHost


def support_row(host: "AppHost", *, compact: bool = False) -> dict:
    """Menu creation never checks the network. Even a cached offer must be revalidated."""
    version = jobs.available()

    def rows() -> list[dict]:
        result = [
            dict(
                label="检查更新…", icon="refresh", detail=f"v{__version__}",
                detail_literal=True, command=host.updates.open,
            ),
            dict(
                label="每天自动检查", icon="clock", kind="check", selected=jobs.enabled(),
                command=host.updates.toggle,
            ),
        ]
        if not compact:
            result.extend([
                dict(kind="separator"),
                dict(label="欢迎与设置…", icon="settings", command=host.open_welcome),
                dict(label="使用反馈…", icon="feedback", command=host.open_feedback),
            ])
        return result

    return dict(
        label="软件更新" if compact else "更新与反馈",
        icon="refresh",
        kind="cascade",
        detail="新版 v{0}" if version else ("" if compact else f"v{__version__}"),
        detail_args=(version,) if version else (),
        detail_literal=not version,
        children=rows,
    )


class Updates:
    """One request per window. Only a manual action may open a dialog or start setup."""

    def __init__(
        self,
        root: tk.Tk,
        quit_app: Callable[[], None],
        *,
        reader: bool = False,
        busy: Callable[[], bool] = lambda: False,
        has_feedback: Callable[[], bool] = lambda: False,
        on_toggle: Callable[[bool], None] | None = None,
    ) -> None:
        self.has_feedback = has_feedback
        self.notice_timer: str | None = None
        self._started = False
        self.on_toggle = on_toggle or self.preferences_changed
        self.root, self.quit_app = root, quit_app
        self.reader = reader
        self.busy = busy
        self.dialog = self.job = self.timer = self.alarm = self.notice = None
        self.automatic = False

    def start(self) -> None:
        if self._started or {"--offline", "--verify", "--test"}.intersection(sys.argv):
            return
        self._started = True
        if jobs.enabled():
            self._schedule(18 if self.reader else 8)

    def _schedule(self, seconds: int) -> None:
        if self.alarm:
            self.root.after_cancel(self.alarm)
        self.alarm = self.root.after(seconds * 1000, self._daily)

    def _daily(self) -> None:
        self.alarm = None
        if self.dialog or self.job:
            self._schedule(60)
            return
        delay = jobs.reserve_check()
        self._schedule(delay or jobs.DAY)
        if not delay:
            self._begin(automatic=True)

    def toggle(self) -> None:
        enabled = not jobs.enabled()
        try:
            settings.write_flag(settings.AUTO_UPDATES, enabled)
        except OSError:
            messagebox.showwarning(ui("墨翎"), ui("无法保存更新设置。"), parent=self.root)
            return
        self.on_toggle(enabled)

    def preferences_changed(self, enabled: bool) -> None:
        if not enabled:
            if self.alarm:
                self.root.after_cancel(self.alarm)
                self.alarm = None
            self.dismiss_notice()
            if self.automatic:
                self._cancel()
        elif self._started:
            self._schedule(18 if self.reader else 8)
        if self.dialog:
            self.dialog.switch.configure(switch=enabled)

    def open(self, offer: release.Release | None = None) -> None:
        self.dismiss_notice()
        if not self.dialog:
            self.dialog = UpdateDialog(self)
            if offer:
                self.dialog.checked(offer)
            elif self.job and self.automatic:
                self.automatic = False
                self.dialog.checking()
            else:
                self._begin()
        self.dialog.win.deiconify()
        self.dialog.win.lift()
        self.dialog.win.focus_force()

    def _begin(self, item=None, *, automatic=False) -> None:
        self._cancel()
        self.automatic = automatic
        if self.dialog:
            if item:
                self.dialog.downloading(item)
            else:
                self.dialog.checking()
        self.job = jobs.Job(item)
        self.job.start()
        self.timer = self.root.after(80, self._poll)

    def _poll(self) -> None:
        self.timer = None
        job = self.job
        if self.automatic and not (jobs.enabled() and jobs.online()):
            self._cancel()
            return
        if not job.done.is_set():
            if self.dialog and job.item:
                self.dialog.show_progress(job.progress, job.item.size)
            self.timer = self.root.after(250 if self.automatic else 100, self._poll)
            return
        auto, self.automatic = self.automatic, False
        if job.error:
            if not auto:
                self.dialog.failed(job.error)
            self._cancel()
            return
        if job.path is not None:
            self.dialog.ready(job.item)
            return
        item = job.item
        self.job = None
        previous = jobs.available()
        try:
            settings.write_text(settings.AVAILABLE_UPDATE, item.version if item else "")
        except OSError:
            pass
        if not auto:
            self.dialog.checked(item)
        elif item and item.version != previous and not self.busy():
            self._notify(item)

    def _notify(self, offer: release.Release) -> None:
        """A short, non-activating hint. The badge remains in the menu across restarts."""
        self.dismiss_notice()
        t = tokens(theme_name())
        scale = dpi_scale(self.root)
        win = self.notice = tk.Toplevel(self.root, bg=t.paper, cursor="hand2")
        win.withdraw()
        win.overrideredirect(True)
        bird = ImageTk.PhotoImage(mascot(t.name, False, "", scale * 0.68), master=win)
        label = tk.Label(
            win, image=bird, compound="left", text=ui("墨翎 v{0} 可用   ·   查看更新", offer.version),
            font=tk_font(t.type.body, True, scale=scale), bg=t.paper, fg=t.ink,
            padx=px(t.space.sm, scale), pady=px(t.space.sm, scale), bd=0,
        )
        label.image = bird
        label.pack(side="left", padx=(px(t.space.xs, scale), 0))
        arrow = card_icon("chevron-right", t.accent, t.paper, scale)
        link = tk.Label(win, image=arrow, bg=t.paper, bd=0)
        link.image = arrow
        link.pack(side="left", padx=(0, px(t.space.sm, scale)))
        win.bind("<Button-1>", lambda _: self.open(offer))
        win.bind("<Button-3>", lambda _: self.dismiss_notice())
        win.update_idletasks()
        width, height = win.winfo_reqwidth(), win.winfo_reqheight()
        _, _, right, bottom = win32.work_area(*self.root.winfo_pointerxy())
        margin = px(t.space.lg, scale)
        x, y = right - width - margin, bottom - height - margin
        win.geometry(f"{width}x{height}+{x}+{y}")
        hwnd = win32.get_hwnd(win)
        win32.make_tool_window(hwnd)
        win32.round_region(hwnd, width, height, height)
        win.deiconify()
        win32.place(hwnd, x, y, width, height)
        self.notice_timer = win.after(7000, self.dismiss_notice)

    def dismiss_notice(self) -> None:
        if self.notice:
            if self.notice_timer:
                self.notice.after_cancel(self.notice_timer)
                self.notice_timer = None
            self.notice.destroy()
            self.notice = None

    def install(self) -> None:
        if win32.event_exists(
            hotkeys.SHOW_EVENT if self.reader else shortcut.READER_SHOW_EVENT
        ):
            warning = (
                ui("请先从翻译菜单退出墨翎，再点安装。")
                if self.reader
                else ui("请先保存代码并关闭代码解读窗口，再点安装。")
            )
            messagebox.showinfo(ui("墨翎"), warning, parent=self.dialog.win)
            return
        if self.has_feedback():
            messagebox.showinfo(
                ui("墨翎"), ui("请先处理未关闭的反馈草稿。"), parent=self.dialog.win
            )
            return
        try:
            self.job.launch()
        except (OSError, release.UpdateError):
            messagebox.showwarning(
                ui("墨翎"), ui("未打开安装程序，墨翎仍在运行。"), parent=self.dialog.win
            )
            return
        self.close()
        self.quit_app()

    def _cancel(self) -> None:
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.job:
            self.job.cancel()
            self.job = None
        self.automatic = False

    def dismiss(self, event=None) -> None:
        self._cancel()
        if self.dialog:
            self.dialog.win.destroy()
            self.dialog = None

    def close(self) -> None:
        self._started = False
        if self.alarm:
            self.root.after_cancel(self.alarm)
            self.alarm = None
        self.dismiss_notice()
        self.dismiss()


class UpdateDialog(InsetForm):
    """The download and interactive setup are separate, explicit actions."""

    def __init__(self, owner: Updates):
        self.owner = owner
        win = self.win = tk.Toplevel(owner.root, class_="InkwingUpdates")
        win.withdraw()
        self.theme = t = tokens(theme_name())
        self.scale = dpi_scale(owner.root)
        self.page = release.LATEST_PAGE
        win.title(ui("墨翎  ·  软件更新"))
        win.resizable(False, False)
        self._area = win32.work_area(*owner.root.winfo_pointerxy())
        self._origin: tuple[int, int] | None = None
        short = self._area[3] - self._area[1] < self.px(430)
        self._padding = t.space.sm if short else t.space.md
        gap, margin = self.px(self._padding), self.px(t.space.lg)
        win.configure(bg=t.bg, padx=margin, pady=gap)
        win.attributes("-topmost", True)
        win.bind("<Escape>", owner.dismiss)
        win.protocol("WM_DELETE_WINDOW", owner.dismiss)
        self.header(win, "refresh", ui("软件更新"), f"Inkwing  v{__version__}").pack(
            fill="x", pady=(0, gap)
        )
        card = self.group(win, padding=self._padding)
        self.title = self.label(card, "", t.type.summary, t.ink)
        self.title.configure(font=tk_font(t.type.summary, True, scale=self.scale))
        self.title.pack(fill="x")
        text_area = tk.Frame(card, bg=t.paper)
        text_area.pack(fill="x", pady=(self.px(t.space.xs), 0))
        # A native scrollbar must not force short status messages to its minimum height.
        text_area.pack_propagate(False)
        self.detail = tk.Text(
            text_area, wrap="word", height=1, width=1, bg=t.paper, fg=t.mute,
            selectbackground=t.primary, selectforeground=t.on_primary,
            bd=0, highlightthickness=0, padx=0, pady=0, spacing3=self.px(2),
            font=self.text_font(t.type.body), cursor="arrow",
        )
        self.scroll = ttk.Scrollbar(text_area, orient="vertical", command=self.detail.yview)
        self.detail.configure(yscrollcommand=self._scroll)
        self.detail.pack(side="left", fill="both", expand=True)
        self.progress = tk.Frame(card, bg=t.paper)
        self.percent = self.label(self.progress, "0%", t.type.small, t.accent)
        self.percent.configure(width=5, anchor="e")
        self.percent.pack(side="right", padx=(self.px(t.space.sm), 0))
        self._fraction = 0.0
        self._painted: tuple[int, int] | None = None
        self.track = tk.Label(self.progress, bg=t.paper, width=1, bd=0, padx=0, pady=0)
        self.track.pack(fill="x", expand=True)
        self.track.bind("<Configure>", lambda event: self._paint_progress(event.width))
        self.rule = tk.Frame(card, bg=t.line, height=1)
        self.rule.pack(fill="x", pady=(gap, self.px(t.space.xs)))
        daily = tk.Frame(card, bg=t.paper)
        daily.pack(fill="x")
        self.switch = self.button(daily, "", owner.toggle)
        self.switch.configure(switch=jobs.enabled())
        self.switch.pack(side="right", padx=(self.px(t.space.md), 0))
        label = self.label(daily, ui("每天自动检查"), t.type.body, t.ink)
        label.configure(cursor="hand2")
        label.bind("<Button-1>", lambda _: self.switch.invoke())
        label.pack(anchor="w")
        self.hint = self.label(
            daily,
            ui("仅查询 GitHub 正式版。离线、仅识别和自定义引擎暂停自动检查。"),
            t.type.small,
            t.mute,
        )
        self.hint.pack(anchor="w", pady=(self.px(t.space.xs), 0))
        bar = tk.Frame(win, bg=t.bg)
        bar.pack(fill="x", pady=(gap, 0))
        self.release_link = self.button(bar, ui("发布页"), self.browse, accent=True)
        self.release_link.pack(side="left", anchor="w")
        self.action = self.button(bar, ui("重新检查"), lambda: None, primary=True, width=112)
        self.cancel = self.button(bar, ui("取消"), owner.dismiss, width=64)
        self.cancel.pack(side="right", padx=(0, self.px(t.space.sm)))
        win32.titlebar(win, t.dark, t.bg, transient=True)

    def _fit(self) -> None:
        """Center the first state, then keep the user's position unless it would clip."""
        win, t = self.win, self.theme
        if win.winfo_ismapped():
            rect = win32.window_rect(win)
            self._origin = rect[:2]
            self._area = win32.monitor_work_area(rect) or self._area
        left, top, right, bottom = self._area
        # Reserve the native frame and title bar outside the Tk client area.
        width = min(self.px(400), right - left - self.px(32))
        inner = width - 2 * self.px(t.space.lg)
        content = inner - 2 * self.px(self._padding)
        self.title.configure(wraplength=content)
        self.hint.configure(wraplength=content - self.switch.winfo_reqwidth() - self.px(t.space.md))
        controls = self.release_link.winfo_reqwidth() + self.cancel.winfo_reqwidth()
        if self.action.winfo_manager():
            controls += self.action.winfo_reqwidth() + self.px(t.space.sm)
        self.release_link.pack_configure(side="top" if controls > inner else "left")
        win.update_idletasks()
        rows = int(self.detail["height"])
        row_height = self.detail.winfo_reqheight() // rows
        fixed = win.winfo_reqheight() - self.detail.master.winfo_reqheight()
        room = bottom - top - self.px(48) - fixed
        visible = max(1, min(rows, room // row_height))
        if visible != rows:
            self.detail.configure(height=visible)
        self.detail.master.configure(height=visible * row_height)
        height = fixed + visible * row_height
        max_x, max_y = right - width - self.px(16), bottom - height - self.px(40)
        x, y = self._origin or ((left + max_x) // 2, (top + max_y) // 2)
        self._origin = x, y = max(left, min(x, max_x)), max(top, min(y, max_y))
        win.geometry(f"{width}x{height}+{x}+{y}")

    def _scroll(self, start: str, end: str) -> None:
        """Only expose a scroll control when the release notes overflow."""
        if float(start) > 0 or float(end) < 1:
            if not self.scroll.winfo_manager():
                self.scroll.pack(side="right", fill="y", padx=(self.px(8), 0))
            self.scroll.set(start, end)
        elif self.scroll.winfo_manager():
            self.scroll.pack_forget()

    def browse(self) -> None:
        try:
            os.startfile(self.page)
        except OSError:
            messagebox.showwarning(ui("墨翎"), self.page, parent=self.win)

    def display(
        self, title: str, body: str, button: str = "", callback: Callable[[], None] | None = None,
        *, lines: int = 2, color: str | None = None, cancel: str = "", progress: bool = False,
    ) -> None:
        self.title.configure(text=title, fg=color or self.theme.ink)
        self.detail.configure(
            state="normal", height=lines,
            wrap="char" if current() in ("zh", "zh-Hant", "ja") and lines < 6 else "word",
        )
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", body)
        self.detail.yview_moveto(0)
        self.detail.configure(state="disabled")
        self.progress.pack_forget()
        if progress:
            self.progress.pack(fill="x", before=self.rule, pady=(self.px(8), 0))
        self.action.pack_forget()
        if button and callback:
            self.action.command = callback
            self.action.configure(text=button)
            self.action.pack(side="right", before=self.cancel)
        self.cancel.configure(text=cancel or (ui("取消") if not button else ui("关闭")))
        self.cancel.pack_configure(padx=(0, self.px(8) if button else 0))
        self._fit()

    def checking(self) -> None:
        self.page = release.LATEST_PAGE
        self.display(ui("正在检查更新…"), ui("只查询版本信息，不会自动下载或安装。"))

    def checked(self, item: release.Release | None) -> None:
        if item is None:
            self.display(
                ui("已是最新版本"), ui("当前没有更新的正式版。"), lines=1, color=self.theme.note,
                cancel=ui("关闭"),
            )
            return
        self.page = item.page
        self.display(
            ui("发现新版 v{0}", item.version),
            item.notes[:4000] or ui("请在发布页查看详情。"),
            ui("下载 {0:.1f} MB", item.size / 1_000_000),
            lambda: self.owner._begin(item),
            lines=6, cancel=ui("稍后"),
        )

    def downloading(self, item: release.Release) -> None:
        self.display(
            ui("正在下载 v{0}", item.version),
            ui("完成后将核对文件大小和 SHA-256。可随时取消。"),
            progress=True,
        )
        self.show_progress(0, item.size)

    def show_progress(self, received: int, size: int) -> None:
        """Render a bounded download percentage from the existing Tk poll."""
        fraction = min(1.0, max(0.0, received / size))
        if self._fraction == fraction:
            return
        self._fraction = fraction
        self.percent.configure(text=f"{max(0, min(100, received * 100 // size))}%")
        self._paint_progress(self.track.winfo_width())

    def _paint_progress(self, width: int) -> None:
        """Rebuild the rounded track only when its width or visible fill changes."""
        filled = round(width * self._fraction)
        if width < 2 or self._painted == (width, filled):
            return
        t = self.theme
        height = self.px(4)
        image = Image.new("RGB", (width * AA, height * AA), t.paper)
        pen = ImageDraw.Draw(image)
        for length, color in ((width, t.well_on(t.paper)), (filled, t.accent)):
            if length:
                rounded(pen, (0, 0, length * AA - 1, image.height - 1), image.height / 2, color)
        self.track.image = ImageTk.PhotoImage(
            image.resize((width, height), Image.Resampling.LANCZOS), master=self.track
        )
        self.track.configure(image=self.track.image)
        self._painted = (width, filled)

    def ready(self, item: release.Release) -> None:
        self.display(
            ui("v{0} 已通过完整性校验", item.version),
            ui(
                "文件大小和 SHA-256 一致。安装包未签名。请先保存内容，继续会退出当前应用并清空临时记录。安装仍需在向导中确认。"
            ),
            ui("退出并打开安装包"),
            self.owner.install,
            lines=5,
            color=self.theme.note,
            cancel=ui("取消"),
        )

    def failed(self, code: str) -> None:
        reason = {
            "rate": ui("GitHub 限流，请稍后再试。"),
            "timeout": ui("访问 GitHub 超时。"),
            "invalid": ui("无法验证版本信息或安装包来源。"),
            "disk": ui("无法安全保存安装包，请检查磁盘和权限。"),
            "integrity": ui("安装包大小或 SHA-256 不符，已停止更新。"),
        }.get(code, ui("暂时无法连接 GitHub。"))
        self.display(
            ui("更新未完成"), reason, ui("重新检查"), self.owner._begin, color=self.theme.danger
        )
