"""Immutable UI tokens. All component dimensions are logical pixels at 96 DPI."""

from dataclasses import dataclass
from functools import lru_cache
from tkinter import Misc, TclError

from PIL import ImageFont

from crow_overlay_app.config import language, settings

THEMES = ("白昼玻璃", "暗夜磨砂", "暖调纸感")
_LEGACY = dict(zip(("冰蓝玻璃", "深色编辑器", "奶油暖色"), THEMES))
TRANSPARENT_KEY = "#ff00fe"
UI_FAMILY = "Microsoft YaHei UI"
CODE_FAMILY = "Consolas"
SYMBOL_FAMILY = "Segoe UI Symbol"
BLACK = "#000000"
WHITE = "#ffffff"


@dataclass(frozen=True, slots=True)
class Typography:
    caption: int = 12
    small: int = 13
    body: int = 14
    input: int = 15
    summary: int = 16
    code: int = 18
    title: int = 21


@dataclass(frozen=True, slots=True)
class Spacing:
    xs: int = 4
    sm: int = 8
    md: int = 12
    lg: int = 16
    xl: int = 22


@dataclass(frozen=True, slots=True)
class Radii:
    field: int = 8
    button: int = 10
    tabs: int = 16
    notice: int = 12
    panel: int = 14
    card: int = 16
    menu: int = 12


@dataclass(frozen=True, slots=True)
class Dimensions:
    """Shared component sizes, independent of the selected appearance."""

    button_height: int = 34
    segment_height: int = 32
    icon: int = 18
    toggle_width: int = 34
    toggle_height: int = 18
    form_width: int = 496
    form_label: int = 92
    form_row: int = 48
    card_gap: int = 9
    card_width: int = 472
    card_height: int = 248
    menu_width: int = 196
    menu_max_width: int = 312
    menu_max_height: int = 384
    menu_row: int = 30
    menu_back: int = 31
    menu_separator: int = 7


@dataclass(frozen=True, slots=True)
class Mascot:
    fur: str = "#252635"
    tail: str = "#343442"
    eye: str = "#fffefa"
    pupil: str = "#10111a"
    blush: str = "#f4979c"
    beak: str = "#ffb73d"
    lower_beak: str = "#ea9224"
    busy: str = "#21bc86"
    error: str = "#ffbd57"
    question: str = "#402701"


@dataclass(frozen=True, slots=True)
class ThemeTokens:
    """The same palette drives Tk widgets and supersampled Pillow artwork."""

    name: str
    dark: bool
    bg: str
    paper: str
    ink: str
    mute: str
    active: str
    accent: str
    note: str
    note_bg: str
    line: str
    hint: str
    primary: str
    on_primary: str
    hover: str
    pressed: str
    frost: str
    specular: str
    slider: str
    shadow: str
    switch_on: str
    switch_off: str
    summary_icon: str
    syntax: tuple[str, ...]
    reader_alpha: int
    mark: str
    danger: str
    danger_bg: str
    disabled: str
    swatch: str
    well_opacity: float
    selector: str = "#0c1833"
    overlay_alpha: float = 0.98
    type: Typography = Typography()
    space: Spacing = Spacing()
    radius: Radii = Radii()
    size: Dimensions = Dimensions()
    mascot: Mascot = Mascot()

    def well_on(self, background: str) -> str:
        """Flatten the neutral translucent inset against a Tk or Pillow backing."""
        return blend(background, WHITE if self.dark else BLACK, self.well_opacity)

    @property
    def well(self) -> str:
        return self.well_on(self.bg)

    @property
    def tile(self) -> str:
        return self.well


@lru_cache(maxsize=128)
def blend(background: str, foreground: str, opacity: float) -> str:
    """Composite two opaque #rrggbb colors without introducing a Tk color key."""
    back = bytes.fromhex(background.removeprefix("#"))
    front = bytes.fromhex(foreground.removeprefix("#"))
    return (
        "#" + bytes(round(a * (1 - opacity) + b * opacity) for a, b in zip(back, front)).hex()
    )


_LIGHT_SYNTAX = ("#9234a6", "#9b5015", "#c01c4e", "#154db0", "#5f765b")
_TOKENS = {
    THEMES[0]: ThemeTokens(
        name=THEMES[0],
        dark=False,
        bg="#f0f2f6",
        paper=WHITE,
        ink="#1d1d1f",
        mute="#62656c",
        active="#0066d7",
        accent="#0066cc",
        note="#14734c",
        note_bg="#e8f5ee",
        line="#d9dce2",
        hint="#edf3fc",
        primary="#006de2",
        on_primary=WHITE,
        hover="#e1e5eb",
        pressed="#005abb",
        frost=WHITE,
        specular=WHITE,
        slider=WHITE,
        shadow="#bac0ca",
        switch_on="#34C759",
        switch_off="#c7c7cc",
        summary_icon="#6654cf",
        syntax=_LIGHT_SYNTAX,
        reader_alpha=95,
        mark="#008565",
        danger="#c32835",
        danger_bg="#fee8ea",
        disabled="#92959c",
        swatch="#d9e5fa",
        well_opacity=0.065,
    ),
    THEMES[1]: ThemeTokens(
        name=THEMES[1],
        dark=True,
        bg="#202124",
        paper="#2c2d31",
        ink="#f5f5f7",
        mute="#b6b8bf",
        active="#146dd0",
        accent="#65b0ff",
        note="#8ce1b5",
        note_bg="#243d34",
        line="#45464b",
        hint="#283446",
        primary="#0a84ff",
        on_primary=WHITE,
        hover="#38393e",
        pressed="#0871dc",
        frost="#343539",
        specular="#535459",
        slider="#626368",
        shadow="#161719",
        switch_on="#30D158",
        switch_off="#57585e",
        summary_icon="#c5a9ff",
        syntax=("#e2a4f4", "#f3c77f", "#f5a4b1", "#8ecaff", "#a4b3be"),
        reader_alpha=98,
        mark="#60e4b0",
        danger="#ff8a8c",
        danger_bg="#4c2b30",
        disabled="#85878e",
        swatch="#34353a",
        well_opacity=0.105,
        mascot=Mascot(fur="#15151e", tail="#16161f"),
    ),
    THEMES[2]: ThemeTokens(
        name=THEMES[2],
        dark=False,
        bg="#f5f1e9",
        paper="#fffcf6",
        ink="#282520",
        mute="#69645b",
        active="#906033",
        accent="#88572d",
        note="#236745",
        note_bg="#e6f0e3",
        line="#e1dbd0",
        hint="#f9f0d9",
        primary="#935825",
        on_primary=WHITE,
        hover="#eae4da",
        pressed="#77451b",
        frost="#fffdf7",
        specular=WHITE,
        slider="#fffefa",
        shadow="#cdc3b3",
        switch_on="#34C759",
        switch_off="#c7c5c0",
        summary_icon="#bc741f",
        syntax=_LIGHT_SYNTAX,
        reader_alpha=98,
        mark="#008565",
        danger="#b23339",
        danger_bg="#fae5e0",
        disabled="#948e84",
        swatch="#f7e7cd",
        well_opacity=0.06,
        mascot=Mascot(fur="#36302f"),
    ),
}


def canonical_name(name: str) -> str:
    """Map historical registry values without rewriting them on startup."""
    return _LEGACY.get(name, name)


def tokens(name: str) -> ThemeTokens:
    return _TOKENS.get(canonical_name(name), _TOKENS[THEMES[0]])


def theme_name() -> str:
    return tokens(settings.read_text(settings.APPEARANCE)).name


def save_theme(name: str) -> None:
    settings.write_choice(settings.APPEARANCE, canonical_name(name), THEMES)


def palette(name: str) -> dict[str, str]:
    """Compatibility view for windows which assign individual widget colors."""
    theme = tokens(name)
    fields = (
        "bg",
        "paper",
        "ink",
        "mute",
        "tile",
        "active",
        "accent",
        "note",
        "line",
        "hint",
        "primary",
        "on_primary",
        "hover",
    )
    return {field: getattr(theme, field) for field in fields}


def dpi_scale(widget: Misc) -> float:
    """Read scale on the Tk thread, then pass the number to Pillow workers."""
    try:
        ratio = float(widget.winfo_fpixels("1i")) / 96
    except (AttributeError, TypeError, ValueError, TclError):
        return 1.0
    return min(2.0, max(0.9, round(ratio, 2)))


def px(value: float, scale: float = 1.0) -> int:
    return round(value * scale)


_FAMILIES = {
    "zh": UI_FAMILY,
    "zh-Hant": "Microsoft JhengHei UI",
    "en": "Segoe UI",
    "ja": "Yu Gothic UI",
    "ko": "Malgun Gothic",
}
_FACES = {
    "zh-Hant": ("msjh.ttc", "msjhbd.ttc"),
    "ja": ("YuGothM.ttc", "YuGothB.ttc"),
    "ko": ("malgun.ttf", "malgunbd.ttf"),
}


def ui_family(locale: str | None = None) -> str:
    return _FAMILIES.get(locale or language.current(), "Segoe UI")


def tk_font(
    size: int, bold: bool = False, *, scale: float = 1.0, family: str | None = None
) -> tuple[str, int, str]:
    """Negative Tk font sizes are already physical pixels."""
    return family or ui_family(), -max(1, px(size, scale)), "bold" if bold else "normal"


@lru_cache(maxsize=192)
def _cached_font(
    pixels: int, bold: bool, face: str | None, locale: str
) -> ImageFont.FreeTypeFont:
    if face:
        return ImageFont.truetype(face, pixels)
    if locale in _FACES:
        try:
            return ImageFont.truetype(_FACES[locale][bool(bold)], pixels)
        except OSError:
            pass
    try:
        return ImageFont.truetype("msyhbd.ttc" if bold else "msyh.ttc", pixels)
    except OSError:
        return ImageFont.truetype("segoeuib.ttf" if bold else "segoeui.ttf", pixels)


def font(
    size: int, bold: bool = False, *, face: str | None = None, locale: str | None = None
) -> ImageFont.FreeTypeFont:
    """Keep the language in the cache key when previewing several scripts at once."""
    return _cached_font(max(1, round(size)), bool(bold), face, locale or language.current())


font.cache_clear = _cached_font.cache_clear


def menu_font(label: str, size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    """Language names need their own script even in a different display language."""
    # Microsoft YaHei lacks the bidirectional arrow in English menu labels.
    if "↔" in label and label.replace("↔", "").isascii():
        return font(size, bold, face="segoeuib.ttf" if bold else "segoeui.ttf")
    locale = next((code for code, name in language.NAMES.items() if label == name), None)
    return font(size, bold, locale=locale)
