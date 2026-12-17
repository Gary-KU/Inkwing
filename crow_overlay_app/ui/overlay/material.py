"""Render bilingual panels, interleaved translations and progress images without Tk."""

from collections.abc import Iterator, Sequence
from functools import lru_cache
from statistics import median
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFilter, ImageOps
from PIL.ImageFont import FreeTypeFont

from crow_overlay_app.config.language import english, ui
from crow_overlay_app.ui.core import theme
from crow_overlay_app.ui.core.drawing import Box, rounded
from crow_overlay_app.ui.core.theme import (
    THEMES,
    TRANSPARENT_KEY,
    ThemeTokens,
    blend,
    px,
    tokens,
)


class TextLayout(NamedTuple):
    """Glyph bounds for a fitted paragraph, excluding line spacing at the edges."""

    font: FreeTypeFont
    lines: list[str]
    boxes: list[Box]
    height: int

    @property
    def width(self) -> int:
        return max(right - left for left, _, right, _ in self.boxes)


def luminance(rgb: Sequence[int]) -> float:
    """Measure foreground and background brightness on the same 8-bit scale."""
    return sum(channel * weight for channel, weight in zip(rgb, (0.299, 0.587, 0.114)))


def colors(im: Image.Image, rect: Box) -> tuple[tuple[int, int, int], str, str]:
    """Choose readable neutral and accent text against the median edge color."""
    sample = im.crop(rect).convert("RGB")
    width, height = sample.size
    edge = [
        sample.getpixel((x, y))
        for y in (0, height - 1)
        for x in range(0, width, max(1, width // 128))
    ]
    edge.extend(
        sample.getpixel((x, y))
        for x in (0, width - 1)
        for y in range(0, height, max(1, height // 64))
    )
    background = tuple(round(median(channel)) for channel in zip(*edge))
    palette = tokens(THEMES[0 if luminance(background) >= 146 else 1])
    return background, palette.ink, palette.accent


def _wrap(text: str, font: FreeTypeFont, width: int) -> Iterator[str]:
    for part in text.splitlines():
        while part:
            low, high = 0, min(len(part), width // 2 + 1)
            while low < high:
                middle = (low + high + 1) // 2
                if font.getlength(part[:middle]) <= width:
                    low = middle
                else:
                    high = middle - 1
            split = max(1, low)
            if 1 < split < len(part) and part[split] in "，。；：、！？）】”":
                split -= 1
            elif split < len(part) and part[split].isascii() and part[split].isalnum():
                space = part.rfind(" ", 0, split + 1)
                if space > split // 2:
                    split = space
            yield part[:split].rstrip()
            part = part[split:].lstrip()


def fit(text: str, width: int, height: int, maximum: int) -> TextLayout | None:
    """Try larger sizes first and measure ink, including descenders and punctuation."""
    if len(text) > 2000 or width < 9 or height < 8:
        return None
    for size in range(maximum, 9, -1):
        font = theme.font(size, locale="zh")
        lines = []
        for line in _wrap(text, font, width):
            lines.append(line)
            if len(lines) > height // max(1, size - 3) + 1:
                break
        else:
            if not lines:
                continue
            boxes = [font.getbbox(line) for line in lines]
            total = sum(box[3] - box[1] for box in boxes) + 3 * (len(lines) - 1)
            layout = TextLayout(font, lines, boxes, total)
            if total <= height and layout.width <= width:
                return layout
    return None


def paint(draw: ImageDraw.ImageDraw, x: int, y: int, layout: TextLayout, ink: str) -> None:
    """Align the top-left ink of each line inside the fitted paragraph."""
    for line, box in zip(layout.lines, layout.boxes):
        draw.text((x - box[0], y - box[1]), line, font=layout.font, fill=ink)
        y += box[3] - box[1] + 3


def text_bounds(im: Image.Image, lines: Sequence[tuple[Box, str]]) -> Box:
    """Use OCR coordinates for alignment even if the selection has wide margins."""
    bounds = [rect for rect, _ in lines]
    if bounds:
        left = max(0, min(r[0] for r in bounds))
        top = max(0, min(r[1] for r in bounds))
        right = min(im.width, max(r[2] for r in bounds))
        bottom = min(im.height, max(r[3] for r in bounds))
        if left < right and top < bottom:
            return left, top, right, bottom
    return 0, 0, im.width, im.height


def _glass(
    thumb: Image.Image, palette: ThemeTokens, panel_width: int, panel_height: int, scale: float
) -> Image.Image:
    blur = ImageOps.fit(thumb, (panel_width, panel_height)).filter(
        ImageFilter.GaussianBlur(px(palette.space.md, scale))
    )
    glass = Image.blend(blur, Image.new("RGB", (panel_width, panel_height), palette.frost), 0.88)
    mask = Image.new("L", (panel_width, panel_height))
    radius = px(palette.radius.panel, scale)
    bounds = (0, 0, panel_width - 1, panel_height - 1)
    rounded(ImageDraw.Draw(mask), bounds, radius, fill=255)
    result = Image.new("RGB", (panel_width, panel_height), TRANSPARENT_KEY)
    result.paste(glass, mask=mask)
    rounded(ImageDraw.Draw(result), bounds, radius, outline=palette.line, width=px(1, scale))
    return result


@lru_cache(12)
def progress_panel(dark: bool, frame: int = 0, *, scale: float = 1.0) -> Image.Image:
    """A small, fixed-size indicator. Animation never needs a fresh capture."""
    palette = tokens(THEMES[int(dark)])
    panel_width, panel_height = (
        px(132 if english() else 112, scale),
        px(palette.size.button_height, scale),
    )
    panel = Image.new("RGB", (panel_width, panel_height), TRANSPARENT_KEY)
    draw = ImageDraw.Draw(panel)
    rounded(
        draw,
        (0, 0, panel_width - 1, panel_height - 1),
        panel_height / 2,
        palette.paper,
        palette.line,
        px(1, scale),
    )
    label = ui("正在翻译")
    font = theme.font(px(palette.type.body, scale))
    left, top, _, bottom = font.getbbox(label)
    draw.text(
        (px(42, scale) - left, (panel_height - bottom - top) // 2),
        label,
        font=font,
        fill=palette.ink,
    )
    dim = blend(palette.paper, palette.mark, 0.35)
    radius = px(2, scale)
    for index in range(3):
        active = index == frame
        x = px(15 + index * palette.space.sm, scale)
        y = panel_height // 2 - (radius if active else 0)
        draw.ellipse(
            (x - radius, y - radius, x + radius, y + radius), fill=palette.mark if active else dim
        )
    return panel


def _translation_panel(
    thumb: Image.Image, palette: ThemeTokens, text: str, width: int, room: int, scale: float
) -> tuple[Image.Image, bool] | None:
    """Show up to six readable lines and point to the full, scrollable card."""
    font = theme.font(px(palette.type.summary, scale), locale="zh")
    caption = theme.font(px(palette.type.caption, scale))
    step = px(palette.type.summary + 7, scale)
    padding = px(34, scale)
    capacity = min(6, room // step)
    lines = []
    for line in _wrap(text, font, width - padding):
        lines.append(line)
        if len(lines) > capacity:
            break
    if not lines or capacity < 1:
        return None
    more = len(lines) > capacity
    hint = ui("切到「卡片」查看全文")
    if more and (capacity < 2 or width < caption.getlength(hint) + padding):
        return None
    if more:
        lines = lines[: capacity - 1]
    boxes = [font.getbbox(line) for line in lines]
    span = max(right - left for left, _, right, _ in boxes)
    if more:
        span = max(span, round(caption.getlength(hint)))
    panel_width = min(width, max(px(64, scale), span + padding))
    panel_height = px(38, scale) + (len(lines) - 1) * step + (step if more else 0)
    panel = _glass(thumb, palette, panel_width, panel_height, scale)
    draw = ImageDraw.Draw(panel)
    rounded(draw, tuple(px(n, scale) for n in (10, 12, 12, 25)), px(1, scale), fill=palette.mark)
    inset = px(palette.space.lg + palette.space.xs, scale)
    for index, (line, box) in enumerate(zip(lines, boxes)):
        draw.text(
            (inset - box[0], px(19, scale) + index * step),
            line,
            font=font,
            fill=palette.ink,
            anchor="lm",
        )
    if more:
        draw.text(
            (inset, panel_height - px(18, scale)),
            hint,
            font=caption,
            fill=palette.mark,
            anchor="lm",
        )
    return panel, palette.dark


def focus_panel(
    im: Image.Image,
    source: str,
    translation: str,
    available: tuple[int, int],
    *,
    separate: bool = False,
    waiting: bool = False,
    dark: bool | None = None,
    scale: float = 1.0,
) -> tuple[Image.Image, bool] | None:
    """Frost only selected pixels. The original crop is already in physical pixels."""
    limit, height = available
    thumb = im.convert("RGB")
    thumb.thumbnail((96, 96))
    if dark is None:
        dark = median(thumb.convert("L").tobytes()) < 112
    palette = tokens(THEMES[int(dark)])
    inset = px(palette.space.lg + palette.space.xs, scale)
    span = limit - px(palette.space.lg, scale)
    width = min(span, px(920, scale), max(px(360, scale), im.width + 2 * inset))
    room = min(height - px(72, scale), px(720, scale)) - px(36, scale)
    if width < px(120, scale) or room < px(40, scale):
        return None
    if separate:
        if waiting:
            return progress_panel(dark, scale=scale), dark
        width = min(span, px(540, scale), max(px(256, scale), im.width))
        return _translation_panel(thumb, palette, translation, width, room, scale)

    # Combine both texts if the selection leaves no space for a separate panel.
    for size in (
        palette.type.title - 1,
        palette.type.code,
        palette.type.summary,
        palette.type.body,
    ):
        original_layout = fit(source, width - 2 * inset, room // 2, px(size - 3, scale))
        if not original_layout:
            continue
        translation_layout = fit(
            translation, width - 2 * inset, room - original_layout.height, px(size, scale)
        )
        if translation_layout:
            break
    else:
        return None
    longest = max(original_layout.width, translation_layout.width)
    panel_width = min(width, max(px(190, scale), im.width + 2 * inset, longest + 2 * inset))
    gap = px(10, scale)
    content = original_layout.height + translation_layout.height + gap
    panel_height = max(
        content + px(26, scale),
        min(room + px(36, scale), im.height + px(palette.space.lg, scale), content + px(70, scale)),
    )
    top = (panel_height - content) // 2
    result = _glass(thumb, palette, panel_width, panel_height, scale)
    draw = ImageDraw.Draw(result)
    radius = px(2, scale)
    margin = px(6, scale)
    rounded(draw, (radius, margin, margin, panel_height - margin - 1), radius, fill=palette.mark)
    paint(draw, inset, top, original_layout, palette.mute)
    paint(draw, inset, top + original_layout.height + gap, translation_layout, palette.ink)
    return result, dark


def interleaved(
    im: Image.Image,
    blocks: Sequence[tuple[Box, str]],
    rects: list[Box],
    typical: int,
) -> Image.Image | None:
    """Use only verified line gaps. Reject the entire layer if any line would overlap."""
    dual = Image.new("RGB", im.size, TRANSPARENT_KEY)
    draw = ImageDraw.Draw(dual)
    occupied = rects.copy()
    for rect, (_, text) in zip(rects, blocks):
        left, top, right, bottom = rect
        height = typical if abs(bottom - top - typical) <= 5 else bottom - top
        # Use the line gap only when the pixels there are genuinely empty.
        width = min(im.width - left - 4, max(right - left, 160))
        layout = fit(text, width, 22, min(18, max(12, height - 3)))
        if not layout:
            return None
        end = left + layout.width + 4
        start = top - layout.height - 5
        if start < 0 or any(
            x < end and far > left and base > start and y < top for x, y, far, base in occupied
        ):
            return None
        band = (left, start, end, top)
        low, high = im.crop(band).convert("L").getextrema()
        if high - low > 34:
            return None
        background, _, accent = colors(im, band)
        draw.rectangle((left, start, end - 1, top - 1), fill=background)
        paint(draw, left + 2, start + 1, layout, accent)
        occupied.append(band)
    return dual


def translation_strip(
    im: Image.Image, blocks: Sequence[tuple[Box, str]], anchor: Box
) -> Image.Image | None:
    """Fit one external strip for dense selections without clipping their contents."""
    text = "\n".join(line for _, line in blocks)
    width = min(840, max(242, im.width))
    layout = fit(text, width - 26, 208, 17)
    if layout is None:
        return None
    width = max(50, min(width, layout.width + 26))
    strip = Image.new("RGB", (width, layout.height + 20), TRANSPARENT_KEY)
    draw = ImageDraw.Draw(strip)
    background, ink, accent = colors(im, anchor)
    rounded(
        draw,
        (0, 0, width - 1, strip.height - 1),
        tokens(THEMES[0]).radius.button,
        fill=background,
        outline=accent,
    )
    paint(draw, 13, 10, layout, ink)
    return strip
