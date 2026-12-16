"""Local translation layers. All coordinates are relative to the captured area."""

from functools import lru_cache
from statistics import median

from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps, ImageChops

from crow_overlay_app.config import settings
from crow_overlay_app.ui.drawing import rounded
from crow_overlay_app.ui.theme import (
    THEMES,
    TRANSPARENT_KEY,
    ThemeTokens,
    blend,
    font as face,
    px,
    tokens,
)

REPLACE = "原位替换"
DUAL = "双语对照"
CARD = "悬浮卡片"
MODES = (REPLACE, DUAL, CARD)
KEY = TRANSPARENT_KEY


def preferred() -> str:
    return settings.read_choice(settings.DISPLAY_MODE, MODES)


def save(name: str) -> None:
    settings.write_choice(settings.DISPLAY_MODE, name, MODES)


def capture_enabled() -> bool:
    return settings.read_flag(settings.INCLUDE_CAPTURE)


def save_capture(enabled: bool) -> None:
    settings.write_flag(settings.INCLUDE_CAPTURE, enabled)


def colors(im, rect):
    a, b, c, e = rect
    sample = im.crop((a, b, c, e)).convert("RGB")
    # The median of the outer edge excludes most foreground glyphs.
    w, h = sample.size
    edge = [sample.getpixel((x, y)) for y in (0, h - 1) for x in range(0, w, max(1, w // 128))]
    edge.extend(sample.getpixel((x, y)) for x in (0, w - 1) for y in range(0, h, max(1, h // 64)))
    bg = tuple(round(median(channel)) for channel in zip(*edge))
    light = sum(v * w for v, w in zip(bg, (0.299, 0.587, 0.114))) >= 146
    t = tokens(THEMES[0 if light else 1])
    return bg, t.ink, t.accent


def _wrap(text, f, width):
    for part in text.splitlines():
        while part:
            lo, hi = 0, min(len(part), width // 2 + 1)
            while lo < hi:
                k = (lo + hi + 1) // 2
                if f.getlength(part[:k]) <= width:
                    lo = k
                else:
                    hi = k - 1
            lo = max(1, lo)
            if lo > 1 and lo < len(part) and part[lo] in "，。；：、！？）】”":
                lo -= 1
            elif lo < len(part) and part[lo].isascii() and part[lo].isalnum():
                space = part.rfind(" ", 0, lo + 1)
                if space > lo // 2:
                    lo = space
            yield part[:lo].rstrip()
            part = part[lo:].lstrip()


def fit(text, width, height, maximum):
    # Use the actual ink bounds so descenders and Chinese punctuation fit.
    if len(text) > 2000 or width < 9 or height < 8:
        return None
    for size in range(maximum, 9, -1):
        f = face(size)
        lines = []
        for line in _wrap(text, f, width):
            lines.append(line)
            if len(lines) > height // max(1, size - 3) + 1:
                break
        else:
            if not lines:
                continue
            boxes = [f.getbbox(s) for s in lines]
            high = sum(box[3] - box[1] for box in boxes) + 3 * (len(lines) - 1)
            if high <= height and all(box[2] - box[0] <= width for box in boxes):
                return f, lines, boxes, high
    return None


def paint(draw, x, y, layout, ink):
    f, lines, boxes, _ = layout
    for line, box in zip(lines, boxes):
        draw.text((x - box[0], y - box[1]), line, font=f, fill=ink)
        y += box[3] - box[1] + 3


def text_bounds(im, lines):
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


def _glass(thumb: Image.Image, t: ThemeTokens, w: int, h: int, scale: float) -> Image.Image:
    blur = ImageOps.fit(thumb, (w, h)).filter(ImageFilter.GaussianBlur(px(t.space.md, scale)))
    glass = Image.blend(blur, Image.new("RGB", (w, h), t.frost), 0.88)
    mask = Image.new("L", (w, h))
    radius = px(t.radius.panel, scale)
    bounds = (0, 0, w - 1, h - 1)
    rounded(ImageDraw.Draw(mask), bounds, radius, fill=255)
    result = Image.new("RGB", (w, h), KEY)
    result.paste(glass, mask=mask)
    rounded(ImageDraw.Draw(result), bounds, radius, outline=t.line, width=px(1, scale))
    return result


@lru_cache(12)
def progress_panel(dark: bool, frame: int = 0, *, scale: float = 1.0) -> Image.Image:
    """A small, fixed-size indicator. Animation never needs a fresh capture."""
    t = tokens(THEMES[int(dark)])
    w, h = px(112, scale), px(t.size.button_height, scale)
    panel = Image.new("RGB", (w, h), KEY)
    draw = ImageDraw.Draw(panel)
    rounded(draw, (0, 0, w - 1, h - 1), h / 2, t.paper, t.line, px(1, scale))
    label = "正在翻译"
    f = face(px(t.type.body, scale))
    left, top, _, bottom = f.getbbox(label)
    draw.text((px(42, scale) - left, (h - bottom - top) // 2), label, font=f, fill=t.ink)
    dim = blend(t.paper, t.mark, 0.35)
    r = px(2, scale)
    for i in range(3):
        active = i == frame
        x = px(15 + i * t.space.sm, scale)
        y = h // 2 - (r if active else 0)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=t.mark if active else dim)
    return panel


def _translation_panel(
    thumb: Image.Image, t: ThemeTokens, text: str, width: int, room: int, scale: float
) -> tuple[Image.Image, bool] | None:
    """Show up to six readable lines and point to the full, scrollable card."""
    f = face(px(t.type.summary, scale))
    caption = face(px(t.type.caption, scale))
    step = px(t.type.summary + 7, scale)
    padding = px(34, scale)
    capacity = min(6, room // step)
    lines = []
    for line in _wrap(text, f, width - padding):
        lines.append(line)
        if len(lines) > capacity:
            break
    if not lines or capacity < 1:
        return None
    more = len(lines) > capacity
    hint = "切到「卡片」查看全文"
    if more and (capacity < 2 or width < caption.getlength(hint) + padding):
        return None
    if more:
        lines = lines[: capacity - 1]
    boxes = [f.getbbox(s) for s in lines]
    span = max(right - left for left, _, right, _ in boxes)
    if more:
        span = max(span, round(caption.getlength(hint)))
    w = min(width, max(px(64, scale), span + padding))
    h = px(38, scale) + (len(lines) - 1) * step + (step if more else 0)
    panel = _glass(thumb, t, w, h, scale)
    draw = ImageDraw.Draw(panel)
    rounded(draw, tuple(px(n, scale) for n in (10, 12, 12, 25)), px(1, scale), fill=t.mark)
    inset = px(t.space.lg + t.space.xs, scale)
    for i, (s, box) in enumerate(zip(lines, boxes)):
        draw.text((inset - box[0], px(19, scale) + i * step), s, font=f, fill=t.ink, anchor="lm")
    if more:
        draw.text((inset, h - px(18, scale)), hint, font=caption, fill=t.mark, anchor="lm")
    return panel, t.dark


def focus_panel(
    im: Image.Image,
    source: str,
    translation: str,
    available: tuple[int, int],
    *,
    separate: bool = False,
    waiting: bool = False,
    scale: float = 1.0,
) -> tuple[Image.Image, bool] | None:
    """Frost only selected pixels. The original crop is already in physical pixels."""
    limit, height = available
    thumb = im.convert("RGB")
    thumb.thumbnail((96, 96))
    dark = median(thumb.convert("L").tobytes()) < 112
    t = tokens(THEMES[int(dark)])
    inset = px(t.space.lg + t.space.xs, scale)
    span = limit - px(t.space.lg, scale)
    width = min(span, px(920, scale), max(px(360, scale), im.width + 2 * inset))
    room = min(height - px(72, scale), px(720, scale)) - px(36, scale)
    if width < px(120, scale) or room < px(40, scale):
        return None
    if separate:
        if waiting:
            return progress_panel(dark, scale=scale), dark
        width = min(span, px(540, scale), max(px(256, scale), im.width))
        return _translation_panel(thumb, t, translation, width, room, scale)

    # If there's no space outside the selection, retain the combined fallback.
    for size in (t.type.title - 1, t.type.code, t.type.summary, t.type.body):
        first = fit(source, width - 2 * inset, room // 2, px(size - 3, scale))
        if not first:
            continue
        second = fit(translation, width - 2 * inset, room - first[-1], px(size, scale))
        if second:
            break
    else:
        return None
    longest = max(right - left for row in (first, second) for left, _, right, _ in row[2])
    w = min(width, max(px(190, scale), im.width + 2 * inset, longest + 2 * inset))
    gap = px(10, scale)
    content = first[-1] + second[-1] + gap
    h = max(
        content + px(26, scale),
        min(room + px(36, scale), im.height + px(t.space.lg, scale), content + px(70, scale)),
    )
    top = (h - content) // 2
    result = _glass(thumb, t, w, h, scale)
    draw = ImageDraw.Draw(result)
    radius = px(2, scale)
    margin = px(6, scale)
    rounded(draw, (radius, margin, margin, h - margin - 1), radius, fill=t.mark)
    paint(draw, inset, top, first, t.mute)
    paint(draw, inset, top + first[-1] + gap, second, t.ink)
    return result, dark


def _distance(a, b):
    # Luminance alone misses e.g. a thin red icon on a neutral button.
    r, g, b = ImageChops.difference(a, b).split()
    return ImageChops.lighter(r, ImageChops.lighter(g, b))


def _surface(src):
    """Interpolate the clean top and bottom borders, including diagonal gradients."""
    w, h = src.size
    top = src.crop((0, 0, w, 1))
    bottom = src.crop((0, h - 1, w, h))
    # A busy edge can be a neighbouring widget, a divider or a photograph.
    # Do not propagate it across the old text.
    edges = (top, bottom, src.crop((0, 0, 1, h)), src.crop((w - 1, 0, w, h)))
    for edge in edges:
        n = max(edge.size)
        if n > 1:
            row = edge if edge.height == 1 else edge.transpose(Image.Transpose.TRANSPOSE)
            if _distance(row.crop((0, 0, n - 1, 1)), row.crop((1, 0, n, 1))).getextrema()[1] > 12:
                return None
    ramp = Image.new("L", (1, h))
    ramp.putdata([round(255 * i / (h - 1)) for i in range(h)])
    return Image.composite(bottom.resize(src.size), top.resize(src.size), ramp.resize(src.size))


def _source_ink(src, delta, bg, fallback):
    """Prefer solid source strokes to antialiased fringes, retaining their hue."""
    hist = delta.histogram()
    pixels = sum(hist[6:])
    if not pixels:
        return fallback
    limit = max(1, pixels // 6)
    count = 0
    for threshold in range(255, 5, -1):
        count += hist[threshold]
        if count >= limit:
            break
    mask = delta.point([0] * threshold + [255] * (256 - threshold))
    channels = src.histogram(mask=mask)
    color = []
    for offset in (0, 256, 512):
        left = count // 2
        for i, amount in enumerate(channels[offset : offset + 256]):
            left -= amount
            if left < 0:
                color.append(i)
                break

    def luminance(rgb):
        return sum(c * k for c, k in zip(rgb, (0.299, 0.587, 0.114)))

    paper, ink = luminance(bg), luminance(color)
    if abs(paper - ink) < 76:
        target = 0 if paper >= 128 else 255
        ratio = min(1, (76 - (ink - paper if target else paper - ink)) / max(1, abs(target - ink)))
        color = [round(c + (target - c) * ratio) for c in color]
    return tuple(color)


def _bold_face(size: int) -> ImageFont.FreeTypeFont:
    return face(size, True)


def _replacement_face(delta):
    # Area relative to contour length estimates stroke width without being
    # biased by a line's length or the spaces between words.
    limit = max(8, round(delta.getextrema()[1] * 0.48))
    mask = delta.point([0] * limit + [255] * (256 - limit))
    box = mask.getbbox()
    if not box or box[2] - box[0] < 15:
        return face
    area = mask.histogram()[255]
    contour = sum(
        ImageChops.difference(mask, ImageChops.offset(mask, x, y)).histogram()[255]
        for x, y in ((1, 0), (0, 1))
    )
    if contour and 2 * area / contour > max(1.32, (box[3] - box[1]) * 0.135):
        return _bold_face
    return face


def _replacement(layer, im, rect, text, rects, typical):
    """Change only the old and new glyph pixels, never an opaque line rectangle."""
    a, b, c, e = rect
    width, height = c - a, e - b
    if height < 11 or width < 6 or len(text) > 2000:
        return False
    src = im.crop(rect).convert("RGB")
    background = _surface(src)
    if background is None:
        return False
    delta = _distance(src, background)
    hist = delta.histogram()
    # Smooth gradients should match behind letters. If little clean background
    # remains, reject texture rather than painting a strip through the picture.
    if sum(hist[:6]) < width * height * 0.32 and sum(hist[6:32]) > width * height * 0.15:
        return False
    bg, fallback, _ = colors(im, rect)
    color = _source_ink(src, delta, bg, fallback)
    font = _replacement_face(delta)
    target = typical if abs(height - typical) <= min(5, typical * 0.22) else height
    # An even number of OCR rows yields a fractional median height.
    maximum = min(42, max(12, round(target) - 3))
    # Only borrow a short, verified run of truly empty pixels. A faint border
    # or an OCR-missed icon must stop expansion even on a similar background.
    right = c
    if font(maximum).getlength(text) > width - 3 and c < im.width:
        end = min(
            [im.width, c + min(96, width // 2)]
            + [x - 2 for x, y, r, d in rects if x >= c and y < e and d > b]
        )
        if end > c:
            extra = im.crop((c, b, end, e)).convert("RGB")
            edge = src.crop((width - 1, 0, width, height)).resize(extra.size)
            diff = _distance(extra, edge).point([0] * 5 + [255] * 251)
            obstruction = diff.getbbox()
            right += max(0, obstruction[0] - 3) if obstruction else end - c
    # Keep the same baseline for short and tall glyphs and a stable em size
    # across neighbouring lines. Prefer a readable fallback to miniature type.
    for size in range(maximum, max(12, round(maximum * 0.85)) - 1, -1):
        f = font(size)
        left, t, r, d = f.getbbox(text)
        if r - left <= right - a - 3 and d - t <= height:
            break
    else:
        return False
    _, top, _, bottom = f.getbbox("国")
    y = max(-t, min(height - d, round((height - top - bottom) / 2)))
    patch = im.crop((a, b, right, e)).convert("RGB")
    clean = delta.point([0] * 4 + [255] * 252)
    patch.paste(background, (0, 0), clean)
    changed = Image.new("L", patch.size)
    changed.paste(clean)
    glyphs = Image.new("L", patch.size)
    ImageDraw.Draw(glyphs).text((2 - left, y), text, font=f, fill=255)
    patch.paste(color, (0, 0, *patch.size), glyphs)
    changed = ImageChops.lighter(changed, glyphs.point([0] + [255] * 255))
    layer.paste(patch, (a, b), changed)
    return True


def _prose_lines(text, font, width):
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


def _layout_prose(text, width, height, typical):
    """Choose a legible size, then paginate instead of shrinking indefinitely."""
    # Keep Chinese prose close to the original x-height, with room for strokes.
    minimum = min(12, max(9, min(height, width) - 1))
    maximum = max(minimum, min(20, round(typical * 1.35), height - 1, width - 1))
    for size in range(maximum, minimum - 1, -1):
        font = face(size)
        step = size + max(2, round(size * 0.19))
        lines = list(_prose_lines(text, font, width))
        rows = max(1, (height + step - size) // step)
        if len(lines) <= rows:
            break
    return font, step, rows, lines


def _write_page(image, spec, page):
    (x, y, r, b), ink, f, step, n, lines = spec
    start = min(page, (len(lines) - 1) // n) * n
    d = ImageDraw.Draw(image)
    visible = lines[start : start + n]
    margin = min(3, max(0, (b - y - f.size - (len(visible) - 1) * step) // 2))
    for i, s in enumerate(visible):
        left, t, right, bottom = f.getbbox(s)
        top = y + margin + i * step
        baseline = min(b - bottom, max(y - t, top + (f.size - t - bottom) // 2))
        d.text((x - left, baseline), s, font=f, fill=ink)


class InlinePages:
    """Retain one full-size overlay, even when the selection spans many pages."""

    def __init__(self, im, blocks, source):
        w, h = im.size
        self.image = Image.new("RGB", im.size, KEY)
        self.overflow = []
        self.count = 1
        self.index = 0
        typical = max(1, median(b - y for (x, y, r, b), s in source))
        rects = [
            (max(0, x - 2), max(0, y - 2), min(w, r + 2), min(h, b + 2))
            for (x, y, r, b), _ in blocks
        ]
        originals = {rect for rect, _ in source}
        for rect, (box, text) in zip(rects, blocks):
            if not text.strip():
                continue
            x, y, r, b = rect
            if x >= r or y >= b:
                continue
            if box in originals and _replacement(self.image, im, rect, text, rects, typical + 4):
                continue
            # A paragraph's external border is much cleaner than the 1–2 px
            # gaps between typeset lines. Rebuild only this block, not its neighbours.
            if len(blocks) == 1 and (r - x < 16 or b - y < 11):
                x, y, r, b = rect = (0, 0, w, h)
            sample = im.crop(rect).convert("RGB")
            bg, ink, _ = colors(im, rect)
            clean = _surface(sample) if sample.height > 1 else None
            if clean is None:
                clean = Image.new("RGB", sample.size, bg)
            inset = 2 if r - x >= 28 else 0
            f, step, rows, lines = _layout_prose(text, r - x - 2 * inset, b - y, typical)
            if not lines:
                continue
            spec = ((x + inset, y, r - inset, b), ink, f, step, rows, lines)
            self.image.paste(clean, (x, y))
            _write_page(self.image, spec, 0)
            if len(lines) > rows:
                self.overflow.append((rect, clean, spec))
                self.count = max(self.count, (len(lines) + rows - 1) // rows)

    def turn(self, delta):
        index = min(self.count - 1, max(0, self.index + delta))
        if index == self.index:
            return False
        self.index = index
        for (x, y, r, b), clean, spec in self.overflow:
            self.image.paste(clean, (x, y))
            _write_page(self.image, spec, index)
        return True


def render(im, blocks, source=None):
    """Use logical paragraphs when OCR coordinates are available."""
    if source and blocks:
        # Dual mode composes its own panel on demand. Avoid drawing two
        # unused alternatives, including the old strip's repeated font fits.
        pages = InlinePages(im, blocks, source)
        return pages.image, None, None, pages
    w, h = im.size
    replace = Image.new("RGB", (w, h), KEY)
    dual = Image.new("RGB", (w, h), KEY)
    dd = ImageDraw.Draw(dual)
    rects = [
        (max(0, a - 2), max(0, b - 2), min(w, c + 2), min(h, e + 2)) for (a, b, c, e), _ in blocks
    ]
    good = parallel = bool(blocks)
    occupied = rects.copy()
    typical = round(median(e - b for a, b, c, e in rects)) if rects else 0
    for (a, b, c, e), (_, text) in zip(rects, blocks):
        if a >= c or b >= e or not text.strip():
            return None, None, None
        height = typical if abs(e - b - typical) <= 5 else e - b
        if good and not _replacement(replace, im, (a, b, c, e), text, rects, typical):
            good = False
        # Use the line gap only when the pixels there are genuinely empty.
        layout = fit(text, min(w - a - 4, max(c - a, 160)), 22, min(18, max(12, height - 3)))
        if not layout:
            parallel = False
            continue
        end = a + max(r - left for left, _, r, _ in layout[2]) + 4
        top = b - layout[-1] - 5
        if top < 0 or any(
            x < end and right > a and bot > top and y < b for x, y, right, bot in occupied
        ):
            parallel = False
            continue
        band = (a, top, end, b)
        low, high = im.crop(band).convert("L").getextrema()
        if high - low > 34:
            parallel = False
            continue
        bg, _, accent = colors(im, band)
        dd.rectangle((a, top, end - 1, b - 1), fill=bg)
        paint(dd, a + 2, top + 1, layout, accent)
        occupied.append(band)

    # Dense paragraphs get one aligned strip outside the original selection.
    strip = None
    if blocks and (not parallel or not good):
        text = "\n".join(t for _, t in blocks)
        width = min(840, max(242, w))
        layout = fit(text, width - 26, 208, 17)
        if layout:
            width = max(50, min(width, max(r - left for left, _, r, _ in layout[2]) + 26))
            strip = Image.new("RGB", (width, layout[-1] + 20), KEY)
            d = ImageDraw.Draw(strip)
            bg, ink, accent = colors(im, rects[0])
            rounded(
                d,
                (0, 0, width - 1, strip.height - 1),
                tokens(THEMES[0]).radius.button,
                fill=bg,
                outline=accent,
            )
            paint(d, 13, 10, layout, ink)
    return replace if good else None, dual if parallel else None, strip
