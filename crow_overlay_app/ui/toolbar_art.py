"""Toolbar artwork at four samples per pixel, driven by the visible hit map."""

from functools import lru_cache

from PIL import Image, ImageDraw, ImageTk

from crow_overlay_app.ui.drawing import AA, draw_icon, draw_segmented, rounded
from crow_overlay_app.ui.projection import MODES
from crow_overlay_app.ui.theme import THEMES, ThemeTokens, blend, font, px, tokens
from crow_overlay_app.ui.tool_layout import Rect, ToolbarLayout


def _panel(
    draw: ImageDraw.ImageDraw, bounds: tuple[int, int, int, int], theme: ThemeTokens, scale: float
) -> None:
    """A continuous capsule with a fine top reflection."""
    left, top, right, bottom = bounds
    radius = (bottom - top) / 2
    hairline = max(1, px(1, scale))
    rounded(draw, (left, top, right - 1, bottom - 1), radius, theme.paper, theme.line, hairline)
    draw.line(
        (left + radius, top + hairline, right - radius, top + hairline),
        fill=theme.specular,
        width=hairline,
    )


def _finish(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    result = image.resize(size, Image.Resampling.LANCZOS)
    # The top level uses a Tk color key. Blending a translucent corner
    # directly with that key would give even neutral pills a magenta rim.
    result.putalpha(result.getchannel("A").point(lambda x: 255 if x >= 128 else 0))
    return result


def _text(
    draw: ImageDraw.ImageDraw,
    center: tuple[float, float],
    value: str,
    size: int,
    color: str,
    bold: bool = False,
    limit: int | None = None,
) -> None:
    face = font(size, bold)
    if limit and face.getlength(value) > limit:
        while value and face.getlength(value + "…") > limit:
            value = value[:-1]
        value += "…"
    left, top, right, bottom = face.getbbox(value)
    x, y = center
    draw.text(
        (round(x - (left + right) / 2), round(y - (top + bottom) / 2)), value, font=face, fill=color
    )


@lru_cache(40)
def tooltip(label: str, dark: bool, scale: float = 1.0) -> Image.Image:
    """A single-line capsule; its width follows the translated label."""
    theme = tokens(THEMES[int(dark)])
    size = px(theme.type.small, scale * AA)
    width = round(font(size).getlength(label) / AA) + px(theme.space.md * 2, scale)
    height = px(28, scale)
    image = Image.new("RGBA", (width * AA, height * AA))
    draw = ImageDraw.Draw(image)
    _panel(draw, (0, 0, *image.size), theme, scale * AA)
    _text(draw, (image.width / 2, image.height / 2), label, size, theme.ink)
    return _finish(image, (width, height))


def card_icon(name: str, color: str, fill: str, scale: float = 1.0) -> ImageTk.PhotoImage:
    """Wrap the shared line-art icon for a single card action."""
    size = px(18, scale * AA)
    box = px(32, scale), px(30, scale)
    image = Image.new("RGB", tuple(dimension * AA for dimension in box), fill)
    draw_icon(
        ImageDraw.Draw(image),
        name,
        (image.width - size) // 2,
        (image.height - size) // 2,
        color,
        size=size,
    )
    return ImageTk.PhotoImage(image.resize(box, Image.Resampling.LANCZOS))


class _Painter:
    """Render at the exact boundaries used by pointer and tooltip lookup."""

    def __init__(self, row: ToolbarLayout, theme: ThemeTokens, hover: str) -> None:
        self.row = row
        self.theme = theme
        self.hover = hover
        self.scale = row.scale * AA
        self.image = Image.new("RGBA", (row.width * AA, row.height * AA))
        self.draw = ImageDraw.Draw(self.image)
        self.rects = {tool.name: Rect(*(p * AA for p in tool.rect)) for tool in row.tools}
        self.mid = self.image.height // 2
        self.icon_size = self.px(theme.size.icon)
        self.text_size = self.px(theme.type.body)
        self.padding = self.px(theme.space.xs)
        first = self.rects[MODES[0]].left if row.compact else 0
        _panel(self.draw, (first, 0, *self.image.size), theme, self.scale)

    def px(self, size: float) -> int:
        return px(size, self.scale)

    def hover_fill(self, name: str, square: bool = False) -> None:
        if name != self.hover:
            return
        t = self.theme
        rect = self.rects[name]
        height = self.px(28 if self.row.compact else t.size.button_height)
        half = height / 2 if square else (rect.right - rect.left) / 2 - self.padding
        x, y = rect.center
        color = t.danger_bg if name == "close" else t.hover
        rounded(self.draw, (x - half, y - height / 2, x + half, y + height / 2), height / 2, color)

    def icon(self, name: str, x: float, color: str, size: int | None = None) -> None:
        width = self.icon_size if size is None else size
        draw_icon(
            self.draw, name, round(x - width / 2), round(self.mid - width / 2), color, size=width
        )

    def pager(self) -> None:
        t = self.theme
        prev = self.rects["prev"]
        nxt = self.rects["next"]
        _panel(self.draw, (prev.left, 0, nxt.right, nxt.bottom), t, self.scale)
        index = self.row.page_index
        count = self.row.page_count
        for name, rect, active in (("prev", prev, index > 0), ("next", nxt, index + 1 < count)):
            if active and self.hover == name:
                rounded(
                    self.draw,
                    (
                        rect.left + self.padding,
                        self.padding,
                        rect.right - self.padding,
                        rect.bottom - self.padding,
                    ),
                    self.mid,
                    t.hover,
                )
        self.icon("prev", prev.left + self.px(t.space.lg), t.accent if index > 0 else t.disabled)
        self.icon(
            "next", nxt.right - self.px(t.space.lg), t.accent if index + 1 < count else t.disabled
        )
        value = f"{index + 1}/{count}"
        size = self.px(t.type.caption)
        span = nxt.right - prev.left - self.px(t.space.xl * 2)
        size = min(size, int(size * span / max(1, font(size).getlength(value))))
        _text(self.draw, ((prev.left + nxt.right) / 2, self.mid), value, size, t.ink)

    def compact(
        self,
        mode: str,
        live: bool,
        paused: bool,
        waiting: bool,
        capture: bool,
        copied: bool,
        frame: int | None,
    ) -> None:
        t = self.theme
        if self.row.page_count > 1:
            self.pager()
        first, last = self.rects[MODES[0]], self.rects[MODES[-1]]
        well = (
            first.left + self.padding,
            self.padding,
            last.right - self.padding,
            last.bottom - self.padding,
        )
        selected = MODES.index(mode) if mode in MODES else -1
        segments = draw_segmented(self.draw, well, len(MODES), selected, t, scale=self.scale)
        for entry in self.row.tools:
            name = entry.name
            if name in ("prev", "next"):
                continue
            if name in MODES:
                segment = Rect(*segments[MODES.index(name)])
                active = name == mode
                color = t.ink if active or name == self.hover else t.mute
                if not active and name == self.hover:
                    rounded(self.draw, segment, self.mid, blend(t.well, t.specular, 0.22))
                _text(
                    self.draw,
                    segment.center,
                    entry.item.label,
                    self.px(t.type.small),
                    color,
                    active,
                )
                continue
            x, y = self.rects[name].center
            disabled = waiting and (name == "copy" or (name == "retry" and not live))
            enabled = name == "capture" and capture or name == "copy" and copied
            if not disabled:
                self.hover_fill(name, square=True)
            color = t.disabled if disabled else t.mark if enabled else t.ink
            if name == "retry" and waiting and not live and frame is not None:
                r = self.icon_size * 0.36
                bounds = (x - r, y - r, x + r, y + r)
                self.draw.ellipse(bounds, outline=t.disabled, width=self.px(1))
                self.draw.arc(
                    bounds, frame * 45, frame * 45 + 110, fill=t.accent, width=self.px(1.5)
                )
                continue
            if name == "retry" and live:
                name = "play" if paused else "pause"
            if name == "copy" and copied:
                name = "copied"
            if name == "close" and self.hover == name:
                color = t.danger
            self.icon(name, x, color)
        cut = self.rects["close"].left
        r = self.px(t.space.sm)
        self.draw.line((cut, self.mid - r, cut, self.mid + r), fill=t.line, width=self.px(1))

    def home(self, available: bool) -> None:
        t = self.theme
        for entry in self.row.tools:
            if not entry.item.shortcut:
                continue
            name = entry.name
            x, y = self.rects[name].center
            if name == "code" and not available:
                _text(self.draw, (x, y), entry.item.hint, self.text_size, t.disabled)
                continue
            self.hover_fill(name)
            label, shortcut = entry.item.label, entry.item.shortcut
            size = self.px(t.type.caption)
            key_span = font(size).getlength(shortcut) + self.px(t.space.md)
            title_span = font(self.text_size, True).getlength(label)
            gap = self.px(t.space.sm)
            title_center = x - (key_span + gap) / 2
            key_center = x + (title_span + gap) / 2
            _text(self.draw, (title_center, y), label, self.text_size, t.ink, True)
            half = self.px(11)
            rounded(
                self.draw,
                (key_center - key_span / 2, y - half, key_center + key_span / 2, y + half),
                self.px(t.radius.field),
                t.well,
            )
            _text(self.draw, (key_center, y), shortcut, size, t.mute)

    def running(
        self,
        lang: str,
        expanded: bool,
        live: bool,
        paused: bool,
        locked: bool,
        status: str,
        available: bool,
    ) -> None:
        t = self.theme
        lang_rect = self.rects["lang"]
        self.hover_fill("lang")
        _text(
            self.draw,
            (lang_rect.center[0] - self.px(t.space.sm), self.mid),
            lang,
            self.text_size,
            t.accent,
            True,
        )
        self.icon("chevron-down", lang_rect.right - self.px(t.space.lg), t.accent, self.px(13))
        self.hover_fill("swap", square=True)
        self.icon("swap", self.rects["swap"].center[0], t.ink)
        if expanded:
            retry = ("继续" if paused else "暂停") if live else "重译"
            for name, label in (("retry", retry), ("pin", "已固定" if locked else "固定")):
                self.hover_fill(name)
                color = t.accent if name == "pin" and locked else t.ink
                _text(self.draw, self.rects[name].center, label, self.text_size, color, True)
        else:
            a, b = self.rects["retry"].left, self.rects["pin"].right
            detail = status or (
                "已固定" if locked else "已暂停" if paused else "实时" if live else "单次"
            )
            _text(
                self.draw,
                ((a + b) / 2, self.mid),
                detail,
                self.px(t.type.small),
                t.mute if status else t.accent,
                limit=b - a - self.padding,
            )
        if available:
            self.hover_fill("code")
        _text(
            self.draw,
            self.rects["code"].center,
            "代码",
            self.text_size,
            t.ink if available else t.disabled,
            True,
        )

    def full(
        self,
        expanded: bool,
        lang: str,
        live: bool,
        paused: bool,
        locked: bool,
        status: str,
        available: bool,
    ) -> None:
        t = self.theme
        if self.row.phase == "idle":
            self.home(available)
        elif self.row.phase in ("pick", "waiting"):
            hint = ("实时" if live else "单次") + "   ·   框住文字，松手开译"
            _text(
                self.draw,
                (self.image.width / 2, self.mid),
                hint,
                self.px(t.type.input),
                t.ink,
                True,
            )
        else:
            self.running(lang, expanded, live, paused, locked, status, available)
        for name in ("history", "menu", "close"):
            if name in self.rects:
                self.hover_fill(name, square=True)
                color = t.danger if self.hover == name == "close" else t.ink
                self.icon(name, self.rects[name].center[0], color)


@lru_cache(48)
def render(
    row: ToolbarLayout,
    theme: str,
    *,
    hover: str = "",
    expanded: bool = False,
    lang: str = "",
    live: bool = False,
    paused: bool = False,
    locked: bool = False,
    status: str = "",
    available: bool = True,
    mode: str = "",
    waiting: bool = False,
    focus_dark: bool | None = None,
    capture: bool = False,
    copied: bool = False,
    frame: int | None = None,
) -> Image.Image:
    """Paint a toolbar using just the rectangles from its current layout."""
    if row.compact and focus_dark is not None:
        theme = THEMES[int(focus_dark)]
    painter = _Painter(row, tokens(theme), hover)
    if row.compact:
        painter.compact(mode, live, paused, waiting, capture, copied, frame)
    else:
        painter.full(expanded, lang, live, paused, locked, status, available)
    return _finish(painter.image, row.size)


@lru_cache(18)
def mascot(name: str, blink: bool, mood: str, scale: float = 1.0) -> Image.Image:
    """Render Crow independently, so a blink doesn't repaint the toolbar."""
    colors = tokens(name).mascot
    size = px(54, scale)
    image = Image.new("RGBA", (size * AA, size * AA))
    draw = ImageDraw.Draw(image)
    unit = image.width / 58

    def pt(x: float, y: float) -> tuple[int, int]:
        return round(x * unit), round(y * unit)

    def oval(a: float, b: float, c: float, d: float, fill: str) -> None:
        draw.ellipse((*pt(a, b), *pt(c, d)), fill=fill)

    oval(19, 6, 25, 17, colors.fur)
    oval(24, 5, 31, 16, colors.fur)
    oval(8, 11, 50, 50, colors.fur)
    oval(6, 29, 15, 43, colors.tail)
    oval(11, 32, 47, 50, colors.fur)
    for x in (23, 39):
        if blink:
            draw.line((pt(x - 4, 28), pt(x + 4, 28)), fill=colors.eye, width=round(unit * 1.5))
        else:
            oval(x - 5, 22, x + 5, 33, colors.eye)
            y = 23 if mood == "busy" else 26
            oval(x - 1, y, x + 4, y + 6, colors.pupil)
    oval(16, 34, 21, 37, colors.blush)
    oval(42, 33, 47, 36, colors.blush)
    oval(28, 30, 35, 36, colors.beak)
    draw.polygon([pt(28, 33), pt(36, 33), pt(31, 36)], fill=colors.lower_beak)
    if mood == "busy":
        oval(41, 8, 50, 17, colors.busy)
    if mood == "error":
        oval(41, 5, 53, 17, colors.error)
        _text(draw, pt(47, 11), "?", round(unit * 11), colors.question, True)
    return image.resize((size, size), Image.Resampling.LANCZOS)
