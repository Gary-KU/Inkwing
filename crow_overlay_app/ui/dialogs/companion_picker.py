"""Silent, keyboard-accessible companion previews. Tk owns the draft and images."""

import tkinter as tk

from PIL import Image, ImageDraw, ImageFilter, ImageTk

from crow_overlay_app.config import language, settings
from crow_overlay_app.config.characters import CHARACTERS, OFF
from crow_overlay_app.paths import COMPANION_ASSETS
from crow_overlay_app.ui.core.drawing import AA, draw_icon
from crow_overlay_app.ui.companion.orb_art import Artwork
from crow_overlay_app.ui.core.theme import blend, px, tk_font, ui_family


def _portraits(side: int) -> dict[str, Image.Image]:
    """Use the exact desktop button, with a round mask in place of the window region."""
    art = Artwork.from_folder(COMPANION_ASSETS, side)
    mask = Image.new("L", (side * AA, side * AA))
    ImageDraw.Draw(mask).ellipse((0, 0, mask.width - 1, mask.height - 1), 255)
    mask = mask.resize((side, side), Image.Resampling.LANCZOS)
    faces = {}
    for key in CHARACTERS:
        image = art.button(key).convert("RGBA")
        image.putalpha(mask)
        faces[key] = image
    return faces


def _card(theme, width, height, side, portrait, selected):
    w, h, d = width * AA, height * AA, side * AA
    unit = min(w / 142, h / 116)
    bounds = (0, 0, w - 1, h - 1)
    card = Image.new("RGBA", (w, h))
    draw = ImageDraw.Draw(card)
    fill = blend(theme.paper, theme.primary, 0.09) if selected else theme.paper
    edge = theme.primary if selected else theme.line
    draw.rounded_rectangle(bounds, 16 * unit, fill, edge, max(1, round(unit * (2 if selected else .7))))
    cx, cy = w / 2, h / 2
    if portrait is None:
        # A crossed eye communicates that the button will stay hidden.
        tint = theme.well_on(fill)
        draw.ellipse((cx-d/2, cy-d/2, cx+d/2, cy+d/2), fill=tint)
        draw_icon(draw, "eye", cx-d*.27, cy-d*.27, theme.mute, size=d*.54)
        slash = [(cx-d*.2, cy-d*.2), (cx+d*.2, cy+d*.2)]
        draw.line(slash, tint, max(2, round(d*.11)))
        draw.line(slash, theme.mute, max(1, round(d*.044)))
    else:
        shade = Image.new("L", card.size)
        ImageDraw.Draw(shade).ellipse(
            (cx-d*.45, cy-d*.33, cx+d*.45, cy+d*.55), fill=82 if theme.dark else 57
        )
        card.paste("#111628", mask=shade.filter(ImageFilter.GaussianBlur(d*.07)))
    if selected:
        x, y, r = w - 16 * unit, 16 * unit, 10 * unit
        draw.ellipse((x-r, y-r, x+r, y+r), theme.primary)
        draw_icon(draw, "check", x-.7*r, y-.7*r, theme.on_primary, size=1.4*r)
    image = Image.new("RGBA", (width, height + round(8 * unit / AA)))
    image.paste(card.resize((width, height), Image.Resampling.LANCZOS))
    if portrait is not None:
        image.alpha_composite(portrait, ((width-side)//2, (height-side)//2))
    return image


class CompanionPicker:
    def __init__(self, panel, scale, width, height, select):
        self.select = select
        self.scale = scale
        count = len(settings.COMPANIONS)
        self.width = px(width / count - 12, scale)
        self.height = px(height - 50, scale)
        self.side = min(round(self.width * .60), round(self.height * .67))
        self.tiles = {}
        self.images = {}
        self.portraits = None
        self.theme = None
        for index, name in enumerate(settings.COMPANIONS):
            tile = tk.Label(
                panel, compound="top", bd=0, padx=0, pady=0, highlightthickness=0,
                takefocus=True, cursor="hand2", bg=panel["bg"],
            )
            tile.place(relx=(index + 0.5) / count, rely=.5, anchor="center", relheight=1,
                       relwidth=1/count, width=-px(4, scale))
            self.tiles[name] = tile
            for event in ("<Button-1>", "<space>", "<Return>"):
                tile.bind(event, lambda _, key=name: self.choose(key))
            for key, delta in (("<Left>", -1), ("<Right>", 1)):
                target = settings.COMPANIONS[(index + delta) % count]
                tile.bind(key, lambda _, value=target: self.choose(value))
            for event in ("<Enter>", "<FocusIn>"):
                tile.bind(event, lambda _, key=name: self._highlight(key, True))
            for event in ("<Leave>", "<FocusOut>"):
                tile.bind(event, lambda _, key=name: self._highlight(key, False))

    def _highlight(self, name, active):
        ink = self.theme.accent if active or name == self.selected else self.theme.ink
        self.tiles[name].configure(fg=ink)

    def choose(self, name):
        if self.tiles[name]["state"] == "disabled":
            return "break"
        self.tiles[name].focus_set()
        if self.selected != name:
            self.select(name)
            self.refresh(self.theme, self.locale, name)
        return "break"

    def refresh(self, theme, locale, selected):
        if self.portraits is None:
            try:
                self.portraits = _portraits(self.side)
            except (OSError, ValueError):
                # Missing optional files must never block first launch.
                self.portraits = {}
        if self.theme != theme:
            self.images.clear()
        self.theme, self.locale, self.selected = theme, locale, selected
        for name, tile in self.tiles.items():
            chosen = name == selected
            key = name, chosen
            if key not in self.images:
                image = _card(theme, self.width, self.height, self.side,
                              self.portraits.get(name), chosen)
                self.images[key] = ImageTk.PhotoImage(image, master=tile)
            label = language.localized(locale, "不显示" if name == OFF else CHARACTERS[name].label)
            tile.configure(
                image=self.images[key], bg=theme.bg, fg=theme.accent if chosen else theme.ink,
                font=tk_font(15, chosen, scale=self.scale, family=ui_family(locale)),
                wraplength=self.width, text=label,
            )
            if name != OFF and name not in self.portraits:
                tile.configure(state="disabled", disabledforeground=theme.disabled,
                               cursor="arrow", takefocus=False)
