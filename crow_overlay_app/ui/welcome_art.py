"""Inkwing's welcome artwork. Supersample once and animate only the small app badge."""

from math import cos, pi, sin

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from crow_overlay_app.paths import ICON
from crow_overlay_app.ui.drawing import AA, draw_icon
from crow_overlay_app.ui.theme import WHITE, ThemeTokens, px

WIDTH = 580
HEIGHT = 164
BADGE = 92


def _wash(size, colors):
    strip = Image.new("RGB", (len(colors), 1))
    for x, color in enumerate(colors):
        strip.paste(color, (x, 0, x + 1, 1))
    return strip.resize(size, Image.Resampling.BICUBIC)


def currents(t: ThemeTokens, scale: float) -> Image.Image:
    """Layer translucent arcs and narrow highlights around the center of the mark."""
    w, h = px(WIDTH, scale) * 2, px(HEIGHT, scale) * 2
    field = Image.new("RGB", (w, h), t.bg)
    colors = ("#38c6fc", "#35dec6", "#298bff", "#596bf4", "#a779ff", "#ed82b9")
    tint = _wash(field.size, colors)
    softness = Image.new("L", field.size)
    pencil = ImageDraw.Draw(softness)
    for x in range(w):
        middle = h * (0.47 + 0.12 * sin(2 * pi * x / w + 1.35))
        pencil.line((x, middle - h * 0.13, x, middle + h * 0.13), fill=120 if t.dark else 105)
    field.paste(tint, mask=softness.filter(ImageFilter.GaussianBlur(0.165 * h)))

    def curve(x: float, layer: int, u: float) -> float:
        phase = 2 * pi * x
        if layer == 0:
            return 0.52 + 0.16 * cos(phase * 1.31 + 0.13 + u * 1.95) + 0.07 * u
        if layer == 1:
            return 0.47 + 0.20 * sin(phase * 1.15 + 0.62 + u * 1.5) + 0.12 * u
        return 0.40 + 0.15 * sin(phase * 1.53 - 1.27 - u * 1.15) + 0.16 * u

    for layer in range(3):
        alpha = Image.new("L", field.size)
        draw = ImageDraw.Draw(alpha)
        last = None
        for i in range(25):
            u = i / 24
            line = [
                (round(w * x / 144), round(h * curve(x / 144, layer, u))) for x in range(145)
            ]
            if last:
                draw.polygon(last + line[::-1], fill=round(110 * (1 - u) ** 1.6 + 6))
            last = line
        field.paste(tint, mask=alpha)
        shimmer = Image.new("L", field.size)
        pen = ImageDraw.Draw(shimmer)
        for i in range(11):
            u = (i / 11) ** 1.45
            line = [
                (round(w * x / 144), round(h * curve(x / 144, layer, u))) for x in range(145)
            ]
            pen.line(
                line,
                fill=round((105 if i == 0 else 50) * (1 - u)),
                width=max(1, round(1.4 * scale)),
            )
        field.paste(WHITE, mask=shimmer)
    # Blend the edges back into the native title bar and the typography below.
    fade = Image.new("L", (1, h))
    for y in range(h):
        weight = min(1.0, y / (h * 0.26), (h - y - 1) / (h * 0.31))
        fade.putpixel((0, y), round(255 * weight * weight * (3 - 2 * weight)))
    backdrop = Image.new("RGB", field.size, t.bg)
    backdrop.paste(field, mask=fade.resize(field.size))
    return backdrop.resize((w // 2, h // 2), Image.Resampling.LANCZOS)


def mark(scale: float) -> Image.Image:
    """Use the shipped Inkwing icon with a soft contact shadow and light on the rim."""
    unit = scale * 2
    side = round(BADGE * unit)
    with Image.open(ICON) as icon:
        face = icon.convert("RGBA").resize((side, side), Image.Resampling.LANCZOS)
    pad = round(21 * unit)
    size = side + pad * 2
    badge = Image.new("RGBA", (size, size))
    for radius, offset, strength in ((9, 7, 54), (2, 2, 30)):
        shadow = Image.new("L", badge.size)
        shadow.paste(face.getchannel("A"), (pad, pad + round(unit * offset)))
        mask = shadow.filter(ImageFilter.GaussianBlur(radius * unit)).point(
            lambda v, amount=strength: v * amount // 255
        )
        badge.paste("#112133", mask=mask)
        badge.putalpha(ImageChops.lighter(badge.getchannel("A"), mask))
    sheen = ImageOps.invert(Image.linear_gradient("L").resize(face.size))
    sheen = ImageChops.multiply(sheen.point(lambda v: v * v // 1550), face.getchannel("A"))
    face.paste(WHITE, mask=sheen)
    badge.alpha_composite(face, (pad, pad))
    return badge


def tile(kind: str, t: ThemeTokens, scale: float) -> Image.Image:
    """Small settings symbols with rounded line caps and a two-stop enamel fill."""
    side = px(30, scale)
    n = side * AA
    shades = {
        "language": ("#50b2ff", "#0c73ec"),
        "refresh": ("#46dbae", "#0bb082"),
        "startup": ("#b18afa", "#7850e7"),
    }
    tint = _wash((n, n), shades[kind]).transpose(Image.Transpose.ROTATE_270)
    image = Image.new("RGB", (n, n), t.paper)
    cut = Image.new("L", image.size)
    ImageDraw.Draw(cut).rounded_rectangle((0, 0, n - 1, n - 1), radius=0.255 * n, fill=255)
    image.paste(tint, mask=cut)
    draw = ImageDraw.Draw(image)
    thickness = max(2, round(n * 0.05))

    def box(left, top, right, bottom):
        return tuple(round(n * a) for a in (left, top, right, bottom))

    if kind == "language":
        draw.ellipse(box(0.2, 0.2, 0.8, 0.8), outline=WHITE, width=thickness)
        draw.ellipse(box(0.365, 0.2, 0.635, 0.8), outline=WHITE, width=thickness)
        draw.line(box(0.21, 0.5, 0.79, 0.5), fill=WHITE, width=thickness)
    elif kind == "startup":
        draw.arc(box(0.215, 0.245, 0.785, 0.815), -51, 231, fill=WHITE, width=thickness)
        draw.rounded_rectangle(box(0.47, 0.15, 0.53, 0.54), radius=thickness, fill=WHITE)
    else:
        draw_icon(draw, kind, n * 0.16, n * 0.16, WHITE, size=n * 0.68)
    return image.resize((side, side), Image.Resampling.LANCZOS)
