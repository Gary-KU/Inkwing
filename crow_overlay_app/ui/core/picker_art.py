"""Supersampled picker hints and corner grips for color-keyed Tk surfaces."""

from math import ceil

from PIL import Image, ImageDraw
from PIL.ImageFont import FreeTypeFont

from crow_overlay_app.config.language import ui
from crow_overlay_app.ui.core.drawing import AA, draw_icon, rounded
from crow_overlay_app.ui.core.theme import ThemeTokens, blend, font, px


def _finish(image: Image.Image) -> Image.Image:
    """Keep antialiased details without blending the outer edge into the Tk color key."""
    result = image.resize((image.width // AA, image.height // AA), Image.Resampling.LANCZOS)
    result.putalpha(result.getchannel("A").point(lambda a: 255 if a >= 128 else 0))
    return result


def _lines(text: str, face: FreeTypeFont, limit: int) -> list[str]:
    """Keep the full provider name on narrow screens, including long custom hosts."""
    lines = []
    while text and face.getlength(text) > limit:
        low, high = 1, len(text)
        while low < high:
            mid = (low + high + 1) // 2
            if face.getlength(text[:mid]) <= limit:
                low = mid
            else:
                high = mid - 1
        lines.append(text[:low])
        text = text[low:]
    return [*lines, text] if text else lines


def code_hint(
    theme: ThemeTokens, scale: float, provider: str | None, max_width: int
) -> Image.Image:
    """Show the release destination only for auto-send. All dimensions are physical pixels."""
    caption = (
        ui("松手发送给 {0}    ·    右键取消", ui(provider))
        if provider is not None
        else ui("框选代码    ·    右键取消")
    )
    title, _, cancel = caption.rpartition("    ·    ")
    if not title:
        title, cancel = caption, ui("取消")
    unit = min(scale, max_width / 352) * AA
    heading = font(px(theme.type.input, unit), True)
    detail = font(px(theme.type.small, unit))
    key = font(px(theme.type.caption, unit), True, locale="en")
    inset, gap = px(theme.space.sm, unit), px(theme.space.md, unit)
    icon = px(28, unit)
    key_width = ceil(key.getlength("Esc")) + 2 * inset
    cancel_width = ceil(detail.getlength(cancel))
    fixed = 3 * inset + icon + 3 * gap + cancel_width + key_width
    lines = _lines(title, heading, max(heading.size, max_width * AA - fixed))
    step = px(theme.type.input + theme.space.xs, unit)
    width = ceil((fixed + max(heading.getlength(line) for line in lines)) / AA) * AA
    height = ceil((icon + 2 * inset + (len(lines) - 1) * step) / AA) * AA
    image = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(image)
    mid, stroke = height // 2, px(1, unit)
    radius = (icon + 2 * inset) // 2
    rounded(draw, (0, 0, width - 1, height - 1), radius, theme.paper, theme.line, stroke)
    draw.line((radius, stroke, width - radius, stroke), fill=theme.specular, width=stroke)

    draw.ellipse(
        (inset, mid - icon // 2, inset + icon, mid + icon // 2),
        fill=blend(theme.paper, theme.mark, 0.13),
    )
    size = px(theme.size.icon, unit)
    draw_icon(
        draw, "code", inset + (icon - size) / 2, mid - size / 2, theme.mark, size=size
    )

    def text(label: str, face: FreeTypeFont, left: int, center: int, color: str) -> None:
        x, y, _, bottom = face.getbbox(label)
        draw.text((left - x, center - (y + bottom) // 2), label, font=face, fill=color)

    for index, line in enumerate(lines):
        y = mid + index * step - (len(lines) - 1) * step // 2
        text(line, heading, inset + icon + gap, y, theme.ink)
    key_left = width - key_width - inset
    label_left = key_left - inset - cancel_width
    divider = label_left - gap
    draw.line((divider, mid - inset, divider, mid + inset), fill=theme.line, width=stroke)
    text(cancel, detail, label_left, mid, theme.mute)
    half = px(11, unit)
    rounded(
        draw, (key_left, mid - half, width - inset, mid + half),
        px(theme.radius.field, unit), theme.well_on(theme.paper),
    )
    text("Esc", key, key_left + inset, mid, theme.ink)
    return _finish(image)


def corner_grip(theme: ThemeTokens, scale: float) -> Image.Image:
    """A two-tone grip stays visible on both light and dark source pixels."""
    side = px(9, scale) * AA
    image = Image.new("RGBA", (side, side))
    draw = ImageDraw.Draw(image)
    draw.ellipse(
        (0, 0, side - 1, side - 1),
        fill=theme.paper, outline=theme.mark, width=px(2, scale * AA),
    )
    return _finish(image)
