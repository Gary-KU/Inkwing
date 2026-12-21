"""Shared dialog headers, inset groups, scaled form controls and protected key entries."""

import tkinter as tk
from collections.abc import Callable
from io import BytesIO
from tkinter import ttk
from typing import Any

from PIL import Image, ImageDraw, ImageTk

from inkwing.platform import win32
from inkwing.ui.core.controls import Button, surface
from inkwing.ui.core.drawing import AA, draw_icon, rounded
from inkwing.ui.core.theme import ThemeTokens, blend, px, tk_font


def header_icon(
    parent: tk.Misc, t: ThemeTokens, scale: float, icon: str
) -> ImageTk.PhotoImage:
    """Use the same tinted line icon in a form or a live reader toolbar."""
    bg = parent["bg"]
    size = px(36, scale)
    edge = size * AA
    tile = Image.new("RGB", (edge, edge), bg)
    pen = ImageDraw.Draw(tile)
    rounded(
        pen, (0, 0, edge - 1, edge - 1), px(11, scale) * AA,
        blend(t.paper, t.accent, 0.15 if t.dark else 0.10),
        blend(bg, t.accent, 0.18), AA,
    )
    glyph = px(21, scale) * AA
    offset = (edge - glyph) / 2
    draw_icon(pen, icon, offset, offset, t.accent, size=glyph)
    return ImageTk.PhotoImage(tile.resize((size, size), Image.Resampling.LANCZOS), master=parent)


class InsetForm:
    """Hosts provide a themed Toplevel, the row container and the display scale."""

    win: tk.Toplevel
    theme: ThemeTokens
    scale: float

    def header(self, parent: tk.Misc, icon: str, title: str, subtitle: str = "") -> tk.Frame:
        """Draw a shared title lockup with an optical 36 px icon and optional subtitle."""
        t = self.theme
        bg = parent["bg"]
        header = tk.Frame(parent, bg=bg)
        image = header_icon(header, t, self.scale, icon)
        mark = tk.Label(header, image=image, bg=bg, bd=0, padx=0, pady=0)
        mark.image = image
        mark.pack(side="left", padx=(0, self.px(t.space.md)))
        copy = tk.Frame(header, bg=bg)
        copy.pack(side="left", expand=True, fill="x")
        heading = self.label(copy, title, t.type.title, t.ink)
        heading.configure(font=tk_font(20, True, scale=self.scale))
        heading.pack(anchor="w")
        if subtitle:
            caption = self.label(copy, subtitle, t.type.small, t.mute)
            caption.configure(wraplength=self.px(t.size.form_width - 50))
            caption.pack(anchor="w", pady=(self.px(2), 0))
        return header

    def group(self, parent: tk.Misc, *, padding: int = 16, **pack: Any) -> tk.Frame:
        """Pack one inset surface. Padding is measured from the outside of its border."""
        t = self.theme
        pack.setdefault("fill", "x")
        group = surface(
            parent, t.paper, t.radius.card, border=blend(t.bg, t.line, 0.62),
            specular=t.specular, **pack,
        )
        inside = max(0, self.px(padding) - group.master.inset)
        group.configure(padx=inside, pady=inside)
        return group

    def px(self, value: float) -> int:
        """Convert a logical dimension at the dialog’s current DPI."""
        return px(value, self.scale)

    def text_font(self, size: int) -> tuple[str, int, str]:
        return tk_font(size, scale=self.scale)

    def label(self, parent: tk.Misc, text: str, size: int, ink: str) -> tk.Label:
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

    def button(
        self,
        parent: tk.Misc,
        text: str,
        command: Callable[[], object],
        *,
        accent: bool = False,
        primary: bool = False,
        width: int = 0,
    ) -> Button:
        style_tokens = self.theme
        return Button(
            parent,
            text,
            command,
            color=style_tokens.primary if primary else parent["bg"],
            ink=style_tokens.on_primary
            if primary
            else style_tokens.accent
            if accent
            else style_tokens.ink,
            hover=style_tokens.pressed if primary else style_tokens.hover,
            dim=style_tokens.disabled,
            size=style_tokens.type.body if primary else style_tokens.type.small,
            bold=primary,
            height=style_tokens.size.button_height,
            radius=style_tokens.radius.button,
            min_width=width,
            pad=style_tokens.space.sm if text else style_tokens.space.xs,
            theme=style_tokens,
        )

    def row(self, title: str) -> tuple[tk.Frame, tk.Frame]:
        """Return a form row and its input area with the caption column reserved."""
        style_tokens = self.theme
        row = tk.Frame(self.form, bg=style_tokens.paper, height=self.px(style_tokens.size.form_row))
        row.pack_propagate(False)
        row.rule = tk.Frame(row, bg=style_tokens.line, height=1)
        row.caption = self.label(row, title, style_tokens.type.body, style_tokens.ink)
        row.caption.place(x=self.px(style_tokens.space.md), rely=0.5, anchor="w")
        content = tk.Frame(row, bg=style_tokens.paper)
        content.pack(
            fill="both",
            expand=True,
            padx=(self.px(style_tokens.size.form_label), self.px(style_tokens.space.sm)),
        )
        self.rows.append(row)
        return row, content

    def show_rows(self, rows: list[tk.Frame]) -> None:
        style_tokens = self.theme
        for row in self.rows:
            row.pack_forget()
            row.rule.place_forget()
        for index, row in enumerate(rows):
            row.pack(fill="x")
            if index:
                pad = self.px(style_tokens.space.md)
                row.rule.place(x=pad, y=0, relwidth=1, width=-2 * pad)
                row.rule.lift()

    def setup_style(self) -> None:
        """Keep the arrow alive for the lifetime of the Tcl style."""
        style_tokens = self.theme
        style = ttk.Style(self.win)
        for key, value in (
            ("background", style_tokens.paper),
            ("foreground", style_tokens.ink),
            ("selectBackground", style_tokens.primary),
            ("selectForeground", style_tokens.on_primary),
            ("font", self.text_font(style_tokens.type.body)),
        ):
            self.win.option_add(f"*{self.win.winfo_class()}*TCombobox*Listbox.{key}", value)
        size = self.px(style_tokens.size.icon)
        image = Image.new("RGBA", (size * AA, size * AA))
        draw_icon(ImageDraw.Draw(image), "chevron-down", 0, 0, style_tokens.mute, size=size * AA)
        image = image.resize((size, size), Image.Resampling.LANCZOS)
        arrow = f"Crow{size}.downarrow"
        # A named Tcl image and its ttk style share the interpreter's lifetime.
        data = BytesIO()
        image.save(data, format="PNG")
        if arrow not in style.element_names():
            self.win.tk.call("image", "create", "photo", arrow, "-data", data.getvalue())
            style.element_create(arrow, "image", arrow)
        else:
            self.win.tk.call(arrow, "configure", "-data", data.getvalue())
        name = "Model.TCombobox"
        field = "Inkwing.Model.field"
        if field not in style.element_names():
            style.element_create(field, "from", "clam", "Combobox.field")
        style.layout(
            name,
            [
                (arrow, {"side": "right", "sticky": ""}),
                (
                    field,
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
            padding=(self.px(style_tokens.space.xs), self.px(2)),
            foreground=style_tokens.ink,
            fieldbackground=style_tokens.paper,
            background=style_tokens.paper,
            bordercolor=style_tokens.paper,
            insertcolor=style_tokens.accent,
            selectbackground=style_tokens.primary,
            selectforeground=style_tokens.on_primary,
        )
        for key in ("fieldbackground", "bordercolor", "background", "lightcolor", "darkcolor"):
            style.map(name, **{key: [("!disabled", style_tokens.paper)]})
        style.map(
            name,
            foreground=[("readonly", "focus", style_tokens.accent), ("readonly", style_tokens.ink)],
            selectbackground=[("readonly", style_tokens.paper)],
            selectforeground=[("readonly", style_tokens.ink)],
        )

    def entry(self, name: str, variable: tk.StringVar, masked: bool = False) -> tk.Frame:
        """Create a bound entry. Masked entries support press-and-hold reveal."""
        style_tokens = self.theme
        row, content = self.row(name)
        editor = tk.Entry(
            content,
            textvariable=variable,
            relief="flat",
            show="•" if masked else "",
            bg=style_tokens.paper,
            fg=style_tokens.ink,
            insertbackground=style_tokens.accent,
            font=self.text_font(style_tokens.type.body),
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
                color=style_tokens.paper,
                ink=style_tokens.mute,
                dim=style_tokens.disabled,
                hover=style_tokens.hover,
                height=style_tokens.size.segment_height,
                pad=style_tokens.space.xs,
                theme=style_tokens,
            )
            eye.pack(side="right")
            self._revealing = False
            self.win.bind("<Deactivate>", self.mask_key, add="+")
            eye.bind("<ButtonPress-1>", self.reveal_key, add="+")
            eye.bind("<KeyPress-space>", self.reveal_key)
            for event in (
                "<ButtonRelease-1>",
                "<KeyRelease-space>",
                "<FocusOut>",
                "<Leave>",
                "<Unmap>",
            ):
                eye.bind(event, self.mask_key, add="+")
        editor.pack(side="left", fill="x", expand=True, padx=self.px(style_tokens.space.xs))
        return row

    def reveal_key(self, event: tk.Event | None = None) -> None:
        """Only reveal a key once Windows has excluded the native window."""
        if self._revealing or not self.key_entry.get():
            return
        hwnd = win32.get_hwnd(self.win)
        if win32.set_capture(hwnd, include=False):
            self._revealing = True
            self.key_entry.configure(show="")

    def mask_key(self, event: tk.Event | None = None) -> None:
        """Commit the masked frame before allowing this window in screenshots again."""
        if not self._revealing:
            return
        self._revealing = False
        self.key_entry.configure(show="•")
        self.win.update_idletasks()
        if not self._revealing and self.win.winfo_exists():
            if win32.flush() >= 0:
                win32.set_capture(win32.get_hwnd(self.win), include=True)


class ProviderForm(InsetForm):
    """Size model and translation settings to the active monitor without scaling type."""

    _spacing: int | None = None
    _origin: tuple[int, int] | None = None

    def fit_provider(self, hint: tk.Label) -> None:
        """Keep the selector stationary unless the new set of rows would clip."""
        win = self.win
        if win.winfo_ismapped():
            rect = win32.window_rect(win)
            self._origin = rect[:2]
            area = win32.monitor_work_area(rect)
        else:
            area = None
        left, top, right, bottom = area or win32.work_area(*win.winfo_pointerxy())
        available = (bottom - top) / self.scale
        if available < 365:
            gap = 2
        elif available < 440:
            gap = 6
        elif available < 540:
            gap = 8
        else:
            gap = self.theme.space.lg
        if self._spacing != gap:
            self._spacing = gap
            short = gap < self.theme.space.lg
            win.configure(pady=self.px(gap))
            # On very short screens the native title bar already identifies the dialog.
            if available < 440:
                self.heading.pack_forget()
            else:
                self.heading.pack(
                    before=self.provider, fill="x",
                    pady=(0, self.px(gap)) if short else (self.px(4), self.px(18)),
                )
            self.form.master.pack_configure(
                pady=(self.px(gap), 0) if short else (self.px(14), self.px(4))
            )
            height = self.theme.size.form_row
            if short:
                height = max(self.theme.size.button_height + 2, 32 + gap)
            for row in self.rows:
                row.configure(height=self.px(height))
            hint.pack_configure(pady=(self.px(gap / 2), 0))
            self.message.pack_configure(pady=(self.px(min(4, gap / 2)), 0))
            self.apply.master.pack_configure(pady=(self.px(gap), 0))
        win.update_idletasks()
        max_x = right - win.winfo_reqwidth() - self.px(16)
        max_y = bottom - win.winfo_reqheight() - self.px(40)
        x, y = self._origin or ((left + max_x) // 2, (top + max_y) // 2)
        self._origin = x, y = max(left, min(x, max_x)), max(top, min(y, max_y))
        win.geometry(f"+{x}+{y}")
