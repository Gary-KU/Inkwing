"""Render the inline notes HUD on the Tk thread without activating it or capturing it."""

import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

from crow_overlay_app.config.language import ui
from crow_overlay_app.platform import win32
from crow_overlay_app.ui.core.drawing import AA, draw_icon, rounded
from crow_overlay_app.ui.core.theme import ThemeTokens, dpi_scale, font, px, tk_font, tokens
from crow_overlay_app.ui.core.tool_layout import Tool, ToolbarLayout, arrange
from crow_overlay_app.ui.core.toolbar_art import mascot


def position(area: tuple, width: int, height: int) -> tuple[int, int]:
    x, y, right, bottom = area
    work = win32.monitor_work_area(area)
    if work is None:
        return x, bottom + 8
    work_left, work_top, work_right, work_bottom = work
    left = max(work_left + 8, min(x, work_right - width - 8))
    if bottom + height + 16 <= work_bottom:
        return left, bottom + 8
    if y - height - 16 >= work_top:
        return left, y - height - 8
    top = max(work_top + 8, min(y, work_bottom - height - 8))
    if right + width + 16 <= work_right:
        return right + 8, top
    if x - width - 16 >= work_left:
        return x - width - 8, top
    return work_right - width - 8, work_bottom - height - 8


def hud_layout(title: str, theme: ThemeTokens, scale: float) -> ToolbarLayout:
    """The status doubles as an open button. Extra space is reserved for longer messages."""
    title_width = max(144, round(font(px(theme.type.small, AA), True).getlength(title) / AA) + 54)
    tools = (
        Tool("status", title_width, title),
        Tool("open", 60, ui("展开")),
        Tool("close", 42, hint=ui("关闭")),
    )
    return arrange(tools, height=px(44, scale), scale=scale)


def hud_image(row: ToolbarLayout, t: ThemeTokens, hover: str = "") -> Image.Image:
    """Rasterize the controls at four times physical resolution."""
    width, height = row.width * AA, row.height * AA
    image = Image.new("RGB", (width, height), t.bg)
    draw = ImageDraw.Draw(image)
    scale = row.scale * AA
    radius = height // 2
    draw.line((radius, 0, width - radius, 0), fill=t.specular, width=AA)
    for tool in row.tools:
        left, top, right, bottom = (i * AA for i in tool.rect)
        inset = px(6, scale)
        center = (left + right) // 2
        if hover == tool.name:
            fill = t.danger_bg if hover == "close" else t.well
            rounded(
                draw,
                (left + inset, top + inset, right - inset, bottom - inset),
                radius - inset,
                fill,
            )
        if tool.name == "status":
            crow = mascot(t.name, False, "", scale * 0.61)
            image.paste(crow, (px(9, scale), (height - crow.height) // 2), crow)
            draw.text(
                (px(45, scale), radius),
                tool.item.label,
                t.ink,
                font(px(t.type.small, scale), True),
                anchor="lm",
            )
        elif tool.name == "open":
            draw.text(
                (center, radius),
                tool.item.label,
                t.accent,
                font(px(t.type.small, scale), True),
                anchor="mm",
            )
        else:
            size = px(t.size.icon, scale)
            draw_icon(
                draw,
                "close",
                center - size // 2,
                radius - size // 2,
                t.danger if hover == "close" else t.mute,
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

    def hide(self) -> None:
        if self.win:
            self.win.destroy()
        self.win = self.last = None
        self.hover = ""

    def _create(self) -> None:
        reader = self.reader
        win = self.win = tk.Toplevel(reader.root, bg=self.theme.bg)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", self.theme.overlay_alpha)
        self.bar = tk.Label(win, borderwidth=0, padx=0, pady=0, bg=self.theme.bg, cursor="hand2")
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
        if not win32.set_capture(self.handle):
            self.hide()
            raise OSError(ui("无法排除原位提示窗口。"))

    def _paint(self, hover: str) -> None:
        self.hover = hover
        self.photo = ImageTk.PhotoImage(hud_image(self.row, self.theme, hover), master=self.bar)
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

    def display(self, area: tuple, title: str, detail: str = "") -> None:
        scale = dpi_scale(self.reader.root)
        t = self.theme = tokens(self.reader.theme)
        state = (area, title, detail, t.name, scale)
        if self.last == state:
            return
        if not self.win:
            self._create()
        self.row = hud_layout(title, t, scale)
        width, height = self.row.size
        self._paint("")
        win = self.win
        win.configure(bg=t.bg)
        if detail:
            pad = px(t.space.lg, scale)
            self.detail.configure(
                text=detail,
                wraplength=width - 2 * pad,
                fg=t.ink,
                bg=t.bg,
                font=tk_font(t.type.small, scale=scale),
            )
            self.detail.pack(fill="x", padx=pad, pady=(0, pad))
        else:
            self.detail.pack_forget()
        win.update_idletasks()
        height = win.winfo_reqheight()
        x, y = position(area, width, height)
        win.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")
        win.update_idletasks()
        win.deiconify()
        # Preserve the full pill ends even when a readable detail area is expanded.
        win32.round_region(self.handle, width, height, self.row.height)
        if not win32.place(self.handle, x, y, width, height) or not win32.set_capture(self.handle):
            self.hide()
            raise OSError(ui("无法安全显示原位提示。"))
        self.last = state
