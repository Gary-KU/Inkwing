"""A keyboard-accessible preview of the three palettes. The host owns the draft."""

import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

from crow_overlay_app.config.language import localized
from crow_overlay_app.ui.core.drawing import AA, draw_icon
from crow_overlay_app.ui.core.theme import THEMES, blend, px, tk_font, tokens, ui_family


def _sample(theme, width, height, accent=None):
    """Draw a miniature document and translation toolbar using the real theme colors."""
    w, h = width * AA, height * AA
    unit = min(w / 140, h / 105)
    image = Image.new("RGBA", (w, h))
    draw = ImageDraw.Draw(image)
    area = (0, 0, w - 1, h - 1)
    radius = round(15 * unit)
    draw.rounded_rectangle(area, radius, theme.swatch)
    clip = image.getchannel("A")
    draw.ellipse(
        (-w // 2, h * 0.42, w * 1.2, h * 1.7),
        fill=blend(theme.swatch, theme.primary, 0.26),
    )
    draw.ellipse(
        (w * 0.3, h * 0.63, w * 1.5, h * 1.38),
        fill=blend(theme.swatch, theme.primary, 0.4),
    )
    image.putalpha(clip)

    def rect(x, y, x2, y2, r, fill):
        draw.rounded_rectangle((x * w, y * h, x2 * w, y2 * h), r * unit, fill)

    rect(0.15, 0.20, 0.85, 0.82, 8, blend(theme.swatch, theme.shadow, 0.55))
    rect(0.15, 0.17, 0.85, 0.79, 8, theme.paper)
    rect(0.22, 0.27, 0.47, 0.32, 2, theme.ink)
    rect(0.22, 0.40, 0.78, 0.43, 2, blend(theme.paper, theme.ink, 0.36))
    rect(0.22, 0.49, 0.64, 0.52, 2, blend(theme.paper, theme.ink, 0.36))
    rect(0.22, 0.58, 0.73, 0.61, 2, theme.accent)
    rect(0.24, 0.72, 0.76, 0.89, 9, theme.well_on(theme.paper))
    rect(0.27, 0.75, 0.46, 0.86, 6, theme.primary)
    for x in (0.53, 0.62, 0.71):
        r = 2.4 * unit
        draw.ellipse((x * w - r, h * 0.805 - r, x * w + r, h * 0.805 + r), theme.mute)
    if accent is not None:
        draw.rounded_rectangle(area, radius, outline=accent.primary, width=round(2.3 * unit))
        x, y, r = w - 17 * unit, 17 * unit, 10 * unit
        draw.ellipse((x - r, y - r, x + r, y + r), accent.primary)
        draw_icon(draw, "check", x - 7 * unit, y - 7 * unit, accent.on_primary, size=14 * unit)
    preview = Image.new("RGBA", (width, height + round(height * 0.065)))
    preview.paste(image.resize((width, height), Image.Resampling.LANCZOS))
    return preview


class ThemePicker:
    def __init__(self, panel, scale, width, height, select):
        self.tiles = {}
        self.scale = scale
        self.width = px(width / 3 - 12, scale)
        self.height = px(height - 52, scale)
        self.select = select
        self.images = {}
        self.locale = None
        for index, name in enumerate(THEMES):
            tile = tk.Label(
                panel, compound="top", bd=0, padx=0, pady=0, highlightthickness=0,
                takefocus=True, cursor="hand2", bg=panel["bg"],
            )
            tile.place(relx=(index + 0.5) / 3, rely=0.5, anchor="center", relheight=1,
                       relwidth=1 / 3, width=-px(4, scale))
            self.tiles[name] = tile
            for event in ("<Button-1>", "<space>", "<Return>"):
                tile.bind(event, lambda _, key=name: self.choose(key))
            for key, delta in (("<Left>", -1), ("<Right>", 1)):
                target = THEMES[(index + delta) % len(THEMES)]
                tile.bind(key, lambda _, value=target: self.choose(value))
            for event in ("<Enter>", "<FocusIn>"):
                tile.bind(event, lambda _, key=name: self._highlight(key, True))
            for event in ("<Leave>", "<FocusOut>"):
                tile.bind(event, lambda _, key=name: self._highlight(key, False))

    def _highlight(self, name, active):
        ink = self.theme.accent if active or name == self.theme.name else self.theme.ink
        self.tiles[name].configure(fg=ink)

    def choose(self, name):
        self.tiles[name].focus_set()
        self.select(name)
        return "break"

    def refresh(self, theme, locale):
        if self.locale == locale and self.theme == theme:
            return
        self.theme, self.locale = theme, locale
        for name, tile in self.tiles.items():
            selected = theme.name == name
            key = name, selected
            if key not in self.images:
                sample = _sample(
                    tokens(name), self.width, self.height, theme if selected else None
                )
                self.images[key] = ImageTk.PhotoImage(sample, master=tile)
            caption = localized(locale, name)
            size = min(14, max(10, int(self.width / self.scale / len(caption))))
            tile.configure(
                image=self.images[key], bg=theme.bg, fg=theme.accent if selected else theme.ink,
                font=tk_font(size, selected, scale=self.scale, family=ui_family(locale)),
                text=caption,
            )
