"""Nonactivating, screenshot-visible status and fallback notes on the Tk thread."""

import tkinter as tk
from math import ceil

from PIL import Image, ImageDraw, ImageTk

from crow_overlay_app.config.language import ui
from crow_overlay_app.platform import win32
from crow_overlay_app.ui.core.drawing import AA, draw_icon, rounded
from crow_overlay_app.ui.core.immersive import AutoHide, Fade
from crow_overlay_app.ui.core.theme import ThemeTokens, blend, dpi_scale, font, px, tk_font, tokens
from crow_overlay_app.ui.core.tool_layout import Tool, ToolbarLayout, arrange
from crow_overlay_app.ui.core.toolbar_art import mascot


def position(
    area: win32.Rect, width: int, height: int, scale: float = 1.0
) -> tuple[int, int]:
    """Prefer a short vertical gap so the status leaves room at line ends."""
    x, y, right, bottom = area
    work = win32.monitor_work_area(area)
    gap = px(8, scale)
    if work is None:
        return x, bottom + gap
    work_left, work_top, work_right, work_bottom = work
    left = max(work_left + gap, min(x, work_right - width - gap))
    if bottom + height + 2 * gap <= work_bottom:
        return left, bottom + gap
    if y - height - 2 * gap >= work_top:
        return left, y - height - gap
    top = max(work_top + gap, min(y, work_bottom - height - gap))
    if x - width - 2 * gap >= work_left:
        return x - width - gap, top
    if right + width + 2 * gap <= work_right:
        return right + gap, top
    return work_right - width - gap, work_bottom - height - gap


def hud_layout(
    title: str, theme: ThemeTokens, scale: float, *, expanded: bool = False
) -> ToolbarLayout:
    """Measure localized labels at the same physical scale as the visible controls."""
    unit = AA * scale
    face = font(px(theme.type.small, unit), True)
    label = ui("展开")
    open_width = max(56, ceil(face.getlength(label) / unit) + 28)
    title_width = max(108, ceil(face.getlength(title) / unit) + 48)
    close_width = 34
    if expanded:
        title_width = max(title_width, 332 - open_width - close_width)
    tools = (
        Tool("status", title_width, title),
        Tool("open", open_width, label),
        Tool("close", close_width, hint=ui("关闭")),
    )
    return arrange(tools, height=px(38, scale), scale=scale)


def hud_image(
    row: ToolbarLayout, t: ThemeTokens, hover: str = "", *, expanded: bool = False
) -> Image.Image:
    """Keep the rounded silhouette and one-pixel highlight at every DPI."""
    width, height = row.width * AA, row.height * AA
    image = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(image)
    scale = row.scale * AA
    mid = height // 2
    radius = px(t.radius.panel, scale) if expanded else mid
    surface = blend(t.paper, t.frost, 0.36)
    border = blend(surface, t.ink, 0.11)
    rounded(draw, (0, 0, width - 1, height - 1), radius, surface, border, AA)
    if expanded:
        draw.rectangle((0, mid, width, height), fill=surface)
        inset = px(t.space.lg, scale)
        draw.line((inset, height - AA, width - inset, height - AA), fill=border, width=AA)
    draw.line((radius, AA, width - radius, AA), fill=t.specular, width=AA)
    face = font(px(t.type.small, scale), True)

    def text(label: str, x: int, color: str, *, center: bool = False) -> None:
        left, top, right, base = face.getbbox(label)
        offset = (left + right) // 2 if center else left
        draw.text((x - offset, mid - (top + base) // 2), label, color, face)

    for tool in row.tools:
        left, _, right, _ = (i * AA for i in tool.rect)
        inset = px(5, scale)
        center = (left + right) // 2
        over = hover == tool.name
        if tool.name == "status":
            if over:
                rounded(draw, (inset, inset, right - inset, height - inset), mid - inset, t.well)
            crow = mascot(t.name, False, "", scale * 0.54)
            image.alpha_composite(crow, (px(7, scale), mid - crow.height // 2))
            text(tool.item.label, px(38, scale), t.ink)
        elif tool.name == "open":
            fill = blend(surface, t.accent, 0.17 if over else 0.09)
            rounded(draw, (left, inset, right, height - inset), mid - inset, fill)
            text(tool.item.label, center - px(5, scale), t.accent, center=True)
            size = px(12, scale)
            draw_icon(
                draw, "next", right - px(17, scale), mid - size // 2, t.accent, size=size
            )
        else:
            size = px(15, scale)
            center -= px(2, scale)
            if over:
                half = mid - inset
                draw.ellipse((center - half, inset, center + half, height - inset), t.danger_bg)
            draw_icon(
                draw,
                "close",
                center - size // 2,
                mid - size // 2,
                t.danger if over else t.mute,
                size=size,
            )
    return image.resize(row.size, Image.Resampling.LANCZOS)


class InlineHUD:
    """Keep the capsule independent of the annotated screen pixels and input focus."""

    def __init__(self, reader):
        self.reader = reader
        self.win = None
        self.last = None
        self.hover = ""
        self.bounds: win32.Rect | None = None
        self.expanded = False
        self.auto_hide = AutoHide(bar_margin=0)
        self.fade: Fade | None = None
        self.transient = False

    @property
    def theme(self) -> ThemeTokens:
        return tokens(self.reader.theme)

    def hide(self) -> None:
        self.bounds = None
        self.transient = False
        if self.fade and self.fade.job is not None:
            self.win.after_cancel(self.fade.job)
        self.fade = None
        if self.win:
            self.win.destroy()
        self.win = self.last = None
        self.hover = ""

    def _create(self) -> None:
        reader = self.reader
        win = self.win = tk.Toplevel(reader.root, bg=self.theme.paper)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        self.bar = tk.Label(win, borderwidth=0, padx=0, pady=0, cursor="hand2")
        self.bar.pack(fill="x")
        self.bar.bind("<Motion>", self._over)
        self.bar.bind("<Leave>", lambda _: self._paint(""))
        self.bar.bind("<ButtonRelease-1>", self._click)
        self.detail = tk.Label(win, justify="left", anchor="w", cursor="hand2", bd=0)
        self.detail.bind("<ButtonRelease-1>", lambda _: reader.show())
        win.bind("<Button-3>", lambda _: reader.dismiss_hud())
        win.protocol("WM_DELETE_WINDOW", reader.dismiss_hud)
        win.update_idletasks()
        self.handle = win32.get_hwnd(win)
        win32.make_tool_window(self.handle)

    def _paint(self, hover: str) -> None:
        self.hover = hover
        image = hud_image(self.row, self.theme, hover, expanded=self.expanded)
        self.photo = ImageTk.PhotoImage(image, master=self.bar)
        self.bar.configure(image=self.photo)

    def _over(self, event) -> None:
        hover = self.row.hit(event.x, event.y)
        if hover != self.hover:
            self._paint(hover)

    def _click(self, event) -> None:
        action = self.row.hit(event.x, event.y)
        if action == "close":
            self.reader.dismiss_hud()
        elif action:
            self.reader.show()

    def _input(self, visible: bool) -> None:
        """Restore pointer interaction without activating the floating window."""
        win32.click_through(self.handle, not visible)
        if visible:
            win32.make_tool_window(self.handle)

    def follow_pointer(self, region: win32.Rect) -> None:
        """Reuse the active source check. No pointer timer runs while idle."""
        if not self.transient or not self.bounds or not self.fade:
            return
        x, y = self.reader.root.winfo_pointerxy()
        visible = self.auto_hide.visible(region, self.bounds, x, y)
        target = self.theme.reader_alpha / 100 if visible else 0.0
        if self.fade.target != target:
            self._input(visible)
            self.fade.set(target, 0.15)

    def display(
        self, area: win32.Rect, title: str, detail: str = "", *, transient: bool = False
    ) -> None:
        scale = dpi_scale(self.reader.root)
        t = self.theme
        state = (area, title, detail, t.name, scale, transient)
        if self.last == state:
            return
        if not self.win:
            self._create()
        self.expanded = bool(detail)
        self.row = hud_layout(title, t, scale, expanded=self.expanded)
        width, height = self.row.size
        self._paint("")
        win = self.win
        surface = blend(t.paper, t.frost, 0.36)
        win.configure(bg=surface)
        self.transient = transient and not detail
        self.auto_hide.reset()
        if self.fade is None:
            self.fade = Fade(win)
        self.fade.set(t.reader_alpha / 100)
        self._input(True)
        self.bar.configure(bg=surface)
        if detail:
            pad = px(t.space.lg, scale)
            self.detail.configure(
                text=detail,
                wraplength=width - 2 * pad,
                fg=t.ink,
                bg=surface,
                font=tk_font(t.type.small, scale=scale),
            )
            self.detail.pack(fill="x", padx=pad, pady=(px(t.space.sm, scale), pad))
        else:
            self.detail.pack_forget()
        win.update_idletasks()
        height = win.winfo_reqheight()
        x, y = position(area, width, height, scale)
        win.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")
        win.update_idletasks()
        win.deiconify()
        diameter = px(2 * t.radius.panel, scale) if detail else self.row.height
        win32.round_region(self.handle, width, height, diameter)
        if not win32.place(self.handle, x, y, width, height) or not win32.set_capture(
            self.handle, include=True
        ):
            self.hide()
            raise OSError(ui("无法安全显示原位提示。"))
        self.bounds = x, y, x + width, y + height
        self.last = state
