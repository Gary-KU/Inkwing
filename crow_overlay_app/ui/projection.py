"""Local translation layers. All coordinates are relative to the captured area."""

import re
from collections.abc import Iterator, Sequence
from functools import lru_cache
from statistics import median
from typing import NamedTuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps
from PIL.ImageFont import FreeTypeFont

from crow_overlay_app.config import settings
from crow_overlay_app.config.language import english, ui
from crow_overlay_app.ui import theme
from crow_overlay_app.ui.drawing import Box, rounded
from crow_overlay_app.ui.theme import (
    THEMES,
    TRANSPARENT_KEY,
    ThemeTokens,
    blend,
    px,
    tokens,
)

type TextBlocks = Sequence[tuple[Box, str]]
type RGB = tuple[int, int, int]


class PageSpec(NamedTuple):
    """One paragraph and the fixed-size grid used to paginate it."""

    bounds: Box
    ink: str
    font: FreeTypeFont
    step: int
    rows: int
    lines: list[str]


class TextLayout(NamedTuple):
    """Glyph bounds for a fitted paragraph, excluding line spacing at the edges."""

    font: FreeTypeFont
    lines: list[str]
    boxes: list[Box]
    height: int

    @property
    def width(self) -> int:
        return max(right - left for left, _, right, _ in self.boxes)


REPLACE = "原位替换"
DUAL = "双语对照"
CARD = "悬浮卡片"
MODES = (REPLACE, DUAL, CARD)


def preferred() -> str:
    """Load the preferred projection mode."""
    return settings.read_choice(settings.DISPLAY_MODE, MODES)


def save(name: str) -> None:
    """Persist the selected projection mode."""
    settings.write_choice(settings.DISPLAY_MODE, name, MODES)


def capture_enabled() -> bool:
    """Return whether overlays may appear in screenshots."""
    return settings.read_flag(settings.INCLUDE_CAPTURE)


def save_capture(enabled: bool) -> None:
    """Persist the opt-in screenshot setting."""
    settings.write_flag(settings.INCLUDE_CAPTURE, enabled)


def _luminance(rgb: Sequence[int]) -> float:
    return sum(channel * weight for channel, weight in zip(rgb, (0.299, 0.587, 0.114)))


def colors(im: Image.Image, rect: Box) -> tuple[RGB, str, str]:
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
    palette = tokens(THEMES[0 if _luminance(background) >= 146 else 1])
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


def text_bounds(im: Image.Image, lines: TextBlocks) -> Box:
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
    font = theme.font(px(palette.type.summary, scale),locale="zh")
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


def _distance(source: Image.Image, reference: Image.Image) -> Image.Image:
    # Luminance alone misses thin red icons on a neutral button.
    red, green, blue = ImageChops.difference(source, reference).split()
    return ImageChops.lighter(red, ImageChops.lighter(green, blue))


def _surface(source: Image.Image) -> Image.Image | None:
    """Interpolate the clean top and bottom borders, including diagonal gradients."""
    width, height = source.size
    top = source.crop((0, 0, width, 1))
    bottom = source.crop((0, height - 1, width, height))
    # A busy edge can be a neighbouring widget, a divider or a photograph.
    # Do not propagate it across the old text.
    edges = (
        top,
        bottom,
        source.crop((0, 0, 1, height)),
        source.crop((width - 1, 0, width, height)),
    )
    for edge in edges:
        length = max(edge.size)
        if length > 1:
            row = edge if edge.height == 1 else edge.transpose(Image.Transpose.TRANSPOSE)
            if (
                _distance(
                    row.crop((0, 0, length - 1, 1)), row.crop((1, 0, length, 1))
                ).getextrema()[1]
                > 12
            ):
                return None
    ramp = Image.new("L", (1, height))
    ramp.putdata([round(255 * i / (height - 1)) for i in range(height)])
    return Image.composite(
        bottom.resize(source.size), top.resize(source.size), ramp.resize(source.size)
    )


def _source_ink(
    source: Image.Image, delta: Image.Image, background: RGB, fallback: str
) -> RGB | str:
    """Prefer solid source strokes to antialiased fringes, retaining their hue."""
    histogram = delta.histogram()
    pixels = sum(histogram[6:])
    if not pixels:
        return fallback
    limit = max(1, pixels // 6)
    count = 0
    for threshold in range(255, 5, -1):
        count += histogram[threshold]
        if count >= limit:
            break
    mask = delta.point([0] * threshold + [255] * (256 - threshold))
    channels = source.histogram(mask=mask)
    color = []
    for offset in (0, 256, 512):
        left = count // 2
        for i, amount in enumerate(channels[offset : offset + 256]):
            left -= amount
            if left < 0:
                color.append(i)
                break

    paper, ink = _luminance(background), _luminance(color)
    if abs(paper - ink) < 76:
        target = 0 if paper >= 128 else 255
        ratio = min(1, (76 - (ink - paper if target else paper - ink)) / max(1, abs(target - ink)))
        color = [round(c + (target - c) * ratio) for c in color]
    return tuple(color)


def _uses_bold(delta: Image.Image) -> bool:
    """Estimate glyph stroke width using the ratio of area to contour length."""
    limit = max(8, round(delta.getextrema()[1] * 0.48))
    mask = delta.point([0] * limit + [255] * (256 - limit))
    box = mask.getbbox()
    if not box or box[2] - box[0] < 15:
        return False
    area = mask.histogram()[255]
    contour = sum(
        ImageChops.difference(mask, ImageChops.offset(mask, x, y)).histogram()[255]
        for x, y in ((1, 0), (0, 1))
    )
    return contour > 0 and 2 * area / contour > max(1.32, (box[3] - box[1]) * 0.135)


def _identifier_prefix(
    layer: Image.Image, im: Image.Image, rect: Box, original: str, text: str
) -> bool:
    """Fit a translated identifier prefix against its original visible separator."""
    match = re.fullmatch(r"[A-Za-z][A-Za-z0-9]{2,39}\s*([-_])", original.strip())
    if not match:
        return False
    separator = match[1]
    label = text.strip().removesuffix(separator).rstrip()
    if not re.fullmatch(r"[一-鿿]{1,12}", label):
        return False
    left, top, right, bottom = rect
    if not (14 <= right - left <= 800 and 8 <= bottom - top <= 80):
        return False
    sample = im.crop(rect).convert("RGB")
    paper, fallback, _ = colors(im, rect)
    background = Image.new("RGB", sample.size, paper)
    delta = _distance(sample, background)
    limit = max(24, round(delta.getextrema()[1] * 0.3))
    mask = delta.point([0] * limit + [255] * (256 - limit))
    # A few pixels of the adjacent line can inflate the OCR height dramatically.
    bands = re.finditer(rb"[^\x00]+", bytes(mask.getprojection()[1]))
    band = max(bands, key=lambda item: len(item[0]), default=None)
    if band is None or len(band[0]) < 5:
        return False
    start, end = band.span()
    height = end - start
    base = min(sample.height, end + height // 2) if separator == "_" else end
    strip = mask.crop((0, start, sample.width, base))
    # Preserve the actual dash and any stroke of the next letter caught by the crop.
    runs = re.finditer(rb"[^\x00]+", bytes(strip.getprojection()[0]))
    for run in reversed(list(runs)):
        x, edge = run.span()
        if sample.width - edge > max(5, height // 2):
            return False
        _, y, _, lower = strip.crop((x, 0, edge, strip.height)).getbbox()
        if edge - x >= 3 and lower - y <= max(2, height // 4):
            break
    else:
        return False
    if x < sample.width * 0.6:
        return False
    if separator == "-" and not 0.2 <= (y + lower) / (2 * height) <= 0.8:
        return False
    if separator == "_" and lower < height * 0.85:
        return False
    gap = max(2, round(height * 0.22))
    size = min(32, max(12, round(height * 1.25)))
    font = theme.font(size, locale="zh")
    ink_left, ink_top, ink_right, ink_bottom = font.getbbox(label)
    glyph_height = ink_bottom - ink_top
    if ink_right - ink_left > x - gap or glyph_height > sample.height:
        return False
    glyph_top = max(0, min(sample.height - glyph_height, end + 1 - glyph_height))
    if start > glyph_top and delta.crop((0, glyph_top, x - 1, start)).getextrema()[1] > 12:
        return False
    # Restrict erasure to the measured ink band on a flat editor background.
    if any(
        delta.crop((0, row, x - 1, row + 1)).getextrema()[1] > 12
        for row in (start - 1, end)
        if 0 <= row < sample.height
    ):
        return False
    stroke = delta.crop((0, start, x - 1, end))
    color = _source_ink(sample.crop((0, start, x - 1, end)), stroke, paper, fallback)
    changed = Image.new("L", sample.size)
    changed.paste(stroke.point([0] * 4 + [255] * 252), (0, start))
    glyphs = Image.new("L", sample.size)
    ImageDraw.Draw(glyphs).text(
        (x - gap - ink_right, glyph_top - ink_top), label, font=font, fill=255
    )
    background.paste(color, (0, 0, *sample.size), glyphs)
    layer.paste(
        background, (left, top), ImageChops.lighter(changed, glyphs.point([0] + [255] * 255))
    )
    return True


def _replacement(
    layer: Image.Image, im: Image.Image, rect: Box, text: str, rects: Sequence[Box], typical: float
) -> bool:
    """Replace only source and translated glyph pixels on an unobstructed surface."""
    left, top, right, bottom = rect
    width, height = right - left, bottom - top
    if height < 11 or width < 6 or len(text) > 2000:
        return False
    source = im.crop(rect).convert("RGB")
    background = _surface(source)
    if background is None:
        return False
    delta = _distance(source, background)
    histogram = delta.histogram()
    # Smooth gradients should match behind letters. Reject noisy backgrounds.
    if sum(histogram[:6]) < width * height * 0.32 and sum(histogram[6:32]) > width * height * 0.15:
        return False
    paper, fallback, _ = colors(im, rect)
    color = _source_ink(source, delta, paper, fallback)
    bold = _uses_bold(delta)
    target = typical if abs(height - typical) <= min(5, typical * 0.22) else height
    # An even number of OCR rows yields a fractional median height.
    maximum = min(42, max(12, round(target) - 3))
    # Borrow a short, verified run of empty pixels. A faint border or an
    # OCR-missed icon must stop expansion even on a similar background.
    if theme.font(maximum,bold,locale="zh").getlength(text) > width - 3 and right < im.width:
        end = min(
            [im.width, right + min(96, width // 2)]
            + [x - 2 for x, y, _, base in rects if x >= right and y < bottom and base > top]
        )
        if end > right:
            extra = im.crop((right, top, end, bottom)).convert("RGB")
            edge = source.crop((width - 1, 0, width, height)).resize(extra.size)
            diff = _distance(extra, edge).point([0] * 5 + [255] * 251)
            obstruction = diff.getbbox()
            right += max(0, obstruction[0] - 3) if obstruction else end - right
    # Keep the same baseline for short and tall glyphs and a stable em size
    # across neighbouring lines. Prefer a readable fallback to miniature type.
    for size in range(maximum, max(12, round(maximum * 0.85)) - 1, -1):
        font = theme.font(size, bold,locale="zh")
        ink_left, ink_top, ink_right, ink_bottom = font.getbbox(text)
        if ink_right - ink_left <= right - left - 3 and ink_bottom - ink_top <= height:
            break
    else:
        return False
    _, em_top, _, em_bottom = font.getbbox("国")
    y = max(-ink_top, min(height - ink_bottom, round((height - em_top - em_bottom) / 2)))
    patch = im.crop((left, top, right, bottom)).convert("RGB")
    clean = delta.point([0] * 4 + [255] * 252)
    patch.paste(background, (0, 0), clean)
    changed = Image.new("L", patch.size)
    changed.paste(clean)
    glyphs = Image.new("L", patch.size)
    ImageDraw.Draw(glyphs).text((2 - ink_left, y), text, font=font, fill=255)
    patch.paste(color, (0, 0, *patch.size), glyphs)
    changed = ImageChops.lighter(changed, glyphs.point([0] + [255] * 255))
    layer.paste(patch, (left, top), changed)
    return True


def _prose_lines(text: str, font: FreeTypeFont, width: int) -> Iterator[str]:
    # CJK glyphs are full-em in YaHei. Avoid repeated full-string FreeType
    # measurements for each binary search on each line of a long paragraph.
    widths = {}
    for part in text.splitlines():
        start = 0
        while start < len(part):
            used = end = space = 0
            for ch in part[start:]:
                if ch not in widths:
                    widths[ch] = font.size if "\u4e00" <= ch <= "\u9fff" else font.getlength(ch)
                if used + widths[ch] > width and end:
                    break
                used += widths[ch]
                end += 1
                if ch.isspace():
                    space = end
            until = start + end
            if until < len(part) and end > 1:
                if part[until] in "，。；：、！？）】”":
                    until -= 1
                elif space > end // 2 and part[until].isascii() and part[until].isalnum():
                    until = start + space
            line = part[start:until].strip()
            if line:
                yield line
            start = until


def _layout_prose(
    text: str, width: int, height: int, typical: float
) -> tuple[FreeTypeFont, int, int, list[str]]:
    """Choose a legible size, then paginate instead of shrinking indefinitely."""
    # Keep Chinese prose close to the original x-height, with room for strokes.
    minimum = min(12, max(9, min(height, width) - 1))
    maximum = max(minimum, min(20, round(typical * 1.35), height - 1, width - 1))
    for size in range(maximum, minimum - 1, -1):
        font = theme.font(size, locale="zh")
        step = size + max(2, round(size * 0.19))
        lines = list(_prose_lines(text, font, width))
        rows = max(1, (height + step - size) // step)
        if len(lines) <= rows:
            break
    return font, step, rows, lines


def _write_page(image: Image.Image, spec: PageSpec, page: int) -> None:
    (x, y, _, bottom), ink, font, step, rows, lines = spec
    start = min(page, (len(lines) - 1) // rows) * rows
    draw = ImageDraw.Draw(image)
    visible = lines[start : start + rows]
    margin = min(3, max(0, (bottom - y - font.size - (len(visible) - 1) * step) // 2))
    for index, line in enumerate(visible):
        ink_left, ink_top, _, ink_bottom = font.getbbox(line)
        top = y + margin + index * step
        baseline = min(
            bottom - ink_bottom, max(y - ink_top, top + (font.size - ink_top - ink_bottom) // 2)
        )
        draw.text((x - ink_left, baseline), line, font=font, fill=ink)


def _padded_rects(im: Image.Image, blocks: TextBlocks) -> list[Box]:
    """Include a two-pixel sample of the background without reading beyond the crop."""
    return [
        (max(0, x - 2), max(0, y - 2), min(im.width, right + 2), min(im.height, bottom + 2))
        for (x, y, right, bottom), _ in blocks
    ]


class InlinePages:
    """Retain one full-size overlay, even when the selection spans many pages."""

    def __init__(self, im: Image.Image, blocks: TextBlocks, source: TextBlocks) -> None:
        self.image = Image.new("RGB", im.size, TRANSPARENT_KEY)
        self.overflow: list[tuple[Box, Image.Image, PageSpec]] = []
        self.count = 1
        self.index = 0
        typical = max(1, median(bottom - y for (_, y, _, bottom), _ in source))
        rects = _padded_rects(im, blocks)
        originals = {rect for rect, _ in source}
        for rect, (box, text) in zip(rects, blocks):
            if not text.strip():
                continue
            x, y, right, bottom = rect
            if x >= right or y >= bottom:
                continue
            if (
                len(blocks) == len(source) == 1
                and box in originals
                and _identifier_prefix(self.image, im, rect, source[0][1], text)
            ):
                continue
            if box in originals and _replacement(self.image, im, rect, text, rects, typical + 4):
                continue
            # A paragraph's external border is much cleaner than the 1–2 px
            # gaps between typeset lines. Rebuild only this block.
            if len(blocks) == 1 and (right - x < 16 or bottom - y < 11):
                x, y, right, bottom = rect = (0, 0, im.width, im.height)
            sample = im.crop(rect).convert("RGB")
            background, ink, _ = colors(im, rect)
            clean = _surface(sample) if sample.height > 1 else None
            if clean is None:
                clean = Image.new("RGB", sample.size, background)
            inset = 2 if right - x >= 28 else 0
            font, step, rows, lines = _layout_prose(
                text, right - x - 2 * inset, bottom - y, typical
            )
            if not lines:
                continue
            spec = PageSpec((x + inset, y, right - inset, bottom), ink, font, step, rows, lines)
            self.image.paste(clean, (x, y))
            _write_page(self.image, spec, 0)
            if len(lines) > rows:
                self.overflow.append((rect, clean, spec))
                self.count = max(self.count, (len(lines) + rows - 1) // rows)

    def turn(self, delta: int) -> bool:
        """Advance within the available pages and repaint only overflowing blocks."""
        index = min(self.count - 1, max(0, self.index + delta))
        if index == self.index:
            return False
        self.index = index
        for (x, y, _, _), clean, spec in self.overflow:
            self.image.paste(clean, (x, y))
            _write_page(self.image, spec, index)
        return True


type Layers = (
    tuple[Image.Image | None, Image.Image | None, Image.Image | None]
    | tuple[Image.Image, None, None, InlinePages]
)


def render(im: Image.Image, blocks: TextBlocks, source: TextBlocks | None = None) -> Layers:
    """Use logical paragraphs when OCR coordinates are available."""
    if source and blocks:
        # Dual mode composes its own panel on demand. Avoid drawing two
        # unused alternatives, including the old strip's repeated font fits.
        pages = InlinePages(im, blocks, source)
        return pages.image, None, None, pages
    replace = Image.new("RGB", im.size, TRANSPARENT_KEY)
    dual = Image.new("RGB", im.size, TRANSPARENT_KEY)
    draw = ImageDraw.Draw(dual)
    rects = _padded_rects(im, blocks)
    can_replace = can_interleave = bool(blocks)
    occupied = rects.copy()
    typical = round(median(bottom - y for _, y, _, bottom in rects)) if rects else 0
    for rect, (_, text) in zip(rects, blocks):
        left, top, right, bottom = rect
        if left >= right or top >= bottom or not text.strip():
            return None, None, None
        height = typical if abs(bottom - top - typical) <= 5 else bottom - top
        if can_replace and not _replacement(replace, im, rect, text, rects, typical):
            can_replace = False
        # Use the line gap only when the pixels there are genuinely empty.
        width = min(im.width - left - 4, max(right - left, 160))
        layout = fit(text, width, 22, min(18, max(12, height - 3)))
        if not layout:
            can_interleave = False
            continue
        end = left + layout.width + 4
        start = top - layout.height - 5
        if start < 0 or any(
            x < end and far > left and base > start and y < top for x, y, far, base in occupied
        ):
            can_interleave = False
            continue
        band = (left, start, end, top)
        low, high = im.crop(band).convert("L").getextrema()
        if high - low > 34:
            can_interleave = False
            continue
        background, _, accent = colors(im, band)
        draw.rectangle((left, start, end - 1, top - 1), fill=background)
        paint(draw, left + 2, start + 1, layout, accent)
        occupied.append(band)

    # Dense paragraphs get one aligned strip outside the original selection.
    strip = None
    if blocks and (not can_interleave or not can_replace):
        text = "\n".join(line for _, line in blocks)
        width = min(840, max(242, im.width))
        layout = fit(text, width - 26, 208, 17)
        if layout:
            width = max(50, min(width, layout.width + 26))
            strip = Image.new("RGB", (width, layout.height + 20), TRANSPARENT_KEY)
            draw = ImageDraw.Draw(strip)
            background, ink, accent = colors(im, rects[0])
            rounded(
                draw,
                (0, 0, width - 1, strip.height - 1),
                tokens(THEMES[0]).radius.button,
                fill=background,
                outline=accent,
            )
            paint(draw, 13, 10, layout, ink)
    return replace if can_replace else None, dual if can_interleave else None, strip
