"""Shared native inset rows, secure entries and scaled controls for both service dialogs."""

import tkinter as tk
from collections.abc import Callable
from io import BytesIO
from tkinter import ttk

from PIL import Image, ImageDraw

from crow_overlay_app.platform import win32
from crow_overlay_app.ui.core.controls import Button
from crow_overlay_app.ui.core.drawing import AA, draw_icon
from crow_overlay_app.ui.core.theme import px, tk_font


class InsetForm:
    """Hosts provide a themed Toplevel, the row container and the display scale."""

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
            padding=(self.px(style_tokens.space.xs), self.px(2)),
            foreground=style_tokens.ink,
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
        editor.pack(side="left", fill="x", expand=True, padx=self.px(style_tokens.space.xs))
        return row

    def protect(self, event: tk.Event) -> None:
        """Exclude the dialog from screen captures when it becomes visible."""
        if event.widget is self.win:
            win32.set_capture(win32.get_hwnd(self.win))
