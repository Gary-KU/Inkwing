"""Shared antialiased Pillow primitives. All input positions are physical pixels."""

from math import cos, pi, sin

from PIL import ImageDraw

from crow_overlay_app.ui.core.theme import BLACK, WHITE, ThemeTokens, blend

AA = 4
type Box = tuple[int, int, int, int]
type Color = str | tuple[int, ...]


def rounded(
    draw: ImageDraw.ImageDraw,
    box: tuple[float, float, float, float],
    radius: float,
    fill: Color | None = None,
    outline: Color | None = None,
    width: float = 1,
) -> None:
    """Draw a rounded rectangle using Pillow's inclusive bounds."""
    draw.rounded_rectangle(
        box, radius=radius, fill=fill, outline=outline, width=max(1, round(width))
    )


def draw_segmented(
    draw: ImageDraw.ImageDraw,
    box: Box,
    count: int,
    selected: int,
    theme: ThemeTokens,
    *,
    scale: float = 1.0,
) -> list[Box]:
    """Draw a recessed track and raised selection. Return exclusive hit boxes."""
    if count < 1:
        return []
    left, top, right, bottom = map(round, box)
    edges = [left + round((right - left) * index / count) for index in range(count + 1)]
    segments = [(start, top, end, bottom) for start, end in zip(edges, edges[1:])]
    stroke = max(1, round(scale))
    gap = max(1, round(2 * scale))
    radius = min(round(theme.radius.tabs * scale), (bottom - top) // 2)
    rounded(draw, (left, top, right - 1, bottom - 1), radius, theme.well)
    draw.line((left + radius, top, right - radius, top), fill=theme.specular, width=stroke)
    for index in range(1, count):
        if selected not in (index - 1, index):
            height = (bottom - top) // 4
            draw.line(
                (edges[index], top + height, edges[index], bottom - height),
                fill=blend(theme.well, theme.ink, 0.16),
                width=stroke,
            )
    if 0 <= selected < count:
        x, y, end, base = segments[selected]
        slider = (x + gap, y + gap, end - gap - 1, base - gap - 1)
        if slider[0] >= slider[2] or slider[1] >= slider[3]:
            return segments
        edge = max(1, radius - gap)
        for inset, alpha in ((stroke, 0.24), (0, 0.64)):
            shadow = (
                slider[0] - inset,
                slider[1] + stroke - inset,
                slider[2] + inset,
                slider[3] + stroke + inset,
            )
            rounded(draw, shadow, edge + inset, blend(theme.well, theme.shadow, alpha))
        rounded(draw, slider, edge, theme.slider)
        draw.line(
            (slider[0] + edge, slider[1], slider[2] - edge, slider[1]),
            fill=blend(theme.slider, WHITE, 0.22),
            width=stroke,
        )
    return segments


def draw_toggle(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    enabled: bool,
    theme: ThemeTokens,
    *,
    scale: float = 1.0,
    position: float | None = None,
) -> None:
    """Paint a 34×18 logical-pixel switch with a soft shadow under the thumb."""
    width, height = theme.size.toggle_width * scale, theme.size.toggle_height * scale
    amount = float(enabled) if position is None else max(0.0, min(1.0, position))
    track = theme.switch_on if enabled else theme.switch_off
    if position is not None:
        track = blend(theme.switch_off, theme.switch_on, amount)
    rounded(draw, (x, y, x + width - 1, y + height - 1), height / 2, track)
    center_x = x + height / 2 + amount * (width - height)
    center_y = y + height / 2
    radius = height / 2 - 1.5 * scale
    shadow = blend(track, BLACK, 0.18)
    draw.ellipse(
        (
            center_x - radius,
            center_y - radius + scale,
            center_x + radius - 1,
            center_y + radius + scale - 1,
        ),
        fill=shadow,
    )
    draw.ellipse(
        (center_x - radius, center_y - radius, center_x + radius - 1, center_y + radius - 1),
        fill=WHITE,
    )


def draw_icon(
    draw: ImageDraw.ImageDraw,
    kind: str,
    x: float,
    y: float,
    color: str,
    *,
    size: float = 18,
) -> None:
    """Outline icons with rounded ends on a common 18-unit grid."""
    unit = size / 18
    stroke = max(1, round(1.5 * unit))

    def point(local_x: float, local_y: float) -> tuple[int, int]:
        return round(x + unit * local_x), round(y + unit * local_y)

    def line(*coords: float) -> None:
        points = [point(local_x, local_y) for local_x, local_y in zip(coords[::2], coords[1::2])]
        draw.line(points, fill=color, width=stroke, joint="curve")
        radius = (stroke - 1) / 2
        for local_x, local_y in (points[0], points[-1]):
            draw.ellipse(
                (local_x - radius, local_y - radius, local_x + radius, local_y + radius), fill=color
            )

    def box(local_x: float, local_y: float, right: float, bottom: float, radius: float = 2) -> None:
        rounded(
            draw,
            (*point(local_x, local_y), *point(right, bottom)),
            radius * unit,
            outline=color,
            width=stroke,
        )

    def dot(local_x: float, local_y: float, radius: float = 1.25, *, solid: bool = True) -> None:
        draw.ellipse(
            (
                *point(local_x - radius, local_y - radius),
                *point(local_x + radius, local_y + radius),
            ),
            outline=color,
            fill=color if solid else None,
            width=stroke,
        )

    if kind in ("crop", "single"):
        for local_x, local_y, dx, dy in (
            (2, 2, 4, 4),
            (16, 2, -4, 4),
            (2, 16, 4, -4),
            (16, 16, -4, -4),
        ):
            line(local_x + dx, local_y, local_x, local_y, local_x, local_y + dy)
        line(6, 9, 12, 9)
        line(9, 6, 9, 12)
    elif kind == "language":
        dot(9, 9, 7.5, solid=False)
        draw.ellipse((*point(5.8, 1.5), *point(12.2, 16.5)), outline=color, width=stroke)
        line(2, 9, 16, 9)
    elif kind == "live":
        line(1, 9, 5, 9, 7.5, 3, 10.5, 15, 13, 9, 17, 9)
    elif kind == "model":
        for side in range(3):
            angle = 2 * pi * side / 3
            delta = pi / 3
            line(
                9 + 7 * cos(angle),
                9 + 7 * sin(angle),
                9 + 7 * cos(angle + delta),
                9 + 7 * sin(angle + delta),
                9 + 7 * cos(angle + 2 * delta),
                9 + 7 * sin(angle + 2 * delta),
            )
            line(9, 9, 9 + 7 * cos(angle + delta), 9 + 7 * sin(angle + delta))
    elif kind == "paste":
        box(2.5, 3, 15.5, 16.5)
        box(6, 1, 12, 5, 1)
        line(6, 9, 12, 9)
        line(6, 12, 10, 12)
    elif kind in ("copy", "duplicate"):
        box(6, 6, 16.5, 16.5)
        line(3.5, 11, 2, 11, 2, 3, 3, 2, 11, 2, 11, 3.5)
    elif kind in ("copied", "check"):
        line(2.5, 9, 7, 13.5, 15.5, 4.5)
    elif kind in ("tune", "settings"):
        for local_y, local_x in ((5, 6), (13, 12)):
            line(1, local_y, local_x - 2, local_y)
            line(local_x + 2, local_y, 17, local_y)
            dot(local_x, local_y, 2.25, solid=False)
    elif kind in ("clear", "trash"):
        line(2, 4, 16, 4)
        line(7, 1, 11, 1)
        line(4, 4, 5, 16, 13, 16, 14, 4)
        line(7.5, 8, 7.5, 12)
        line(10.5, 8, 10.5, 12)
    elif kind == "back":
        line(7, 4, 2, 9, 7, 14)
        line(2, 9, 16, 9)
    elif kind == "appearance":
        dot(9, 9, 7.5, solid=False)
        draw.pieslice((*point(3.5, 3.5), *point(14.5, 14.5)), 90, 270, fill=color)
    elif kind == "spark":
        for local_x, local_y, spark_radius in ((7.5, 10, 6.75), (14, 3.75, 2.75)):
            shape = (
                (0, -1),
                (0.3, -0.3),
                (1, 0),
                (0.3, 0.3),
                (0, 1),
                (-0.3, 0.3),
                (-1, 0),
                (-0.3, -0.3),
            )
            draw.polygon(
                [
                    point(local_x + dx * spark_radius, local_y + dy * spark_radius)
                    for dx, dy in shape
                ],
                fill=color,
            )
    elif kind in ("menu", "ellipsis"):
        for local_x in (3, 9, 15):
            dot(local_x, 9)
    elif kind in ("close", "x"):
        line(4, 4, 14, 14)
        line(4, 14, 14, 4)
    elif kind == "refresh":
        ring = (*point(1.5, 1.5), *point(16.5, 16.5))
        draw.arc(ring, 200, 340, fill=color, width=stroke)
        draw.arc(ring, 20, 160, fill=color, width=stroke)
        line(11.6, 6.8, 15.6, 6.8, 15.6, 2.8)
        line(6.4, 11.2, 2.4, 11.2, 2.4, 15.2)
    elif kind == "clock":
        dot(9, 9, 7.5, solid=False)
        line(9, 5, 9, 9, 12, 11)
    elif kind in ("history", "retry"):
        draw.arc((*point(1.5, 1.5), *point(16.5, 16.5)), 182, 505, fill=color, width=stroke)
        line(1.5, 4, 1.5, 9, 6, 9)
        if kind == "history":
            line(9, 5, 9, 9, 12, 11)
    elif kind in ("capture", "camera"):
        line(1.5, 6, 1.5, 15, 16.5, 15, 16.5, 5, 13, 5, 11.5, 3, 6.5, 3, 5, 5, 1.5, 5, 1.5, 7)
        dot(9, 9.5, 3, solid=False)
    elif kind == "pause":
        line(6, 3, 6, 15)
        line(12, 3, 12, 15)
    elif kind == "play":
        line(4, 2.5, 15, 9, 4, 15.5, 4, 2.5)
    elif kind in ("prev", "chevron-left"):
        line(11.5, 4, 6.5, 9, 11.5, 14)
    elif kind in ("next", "chevron-right"):
        line(6.5, 4, 11.5, 9, 6.5, 14)
    elif kind == "chevron-down":
        line(4, 6.5, 9, 11.5, 14, 6.5)
    elif kind == "swap":
        line(2, 5.5, 16, 5.5, 12.5, 2)
        line(16, 12.5, 2, 12.5, 5.5, 16)
    elif kind in ("voice", "volume"):
        line(1.5, 6.5, 5, 6.5, 9, 3, 9, 15, 5, 11.5, 1.5, 11.5, 1.5, 6.5)
        for radius in (4.75, 7.5):
            draw.arc(
                (*point(9 - radius, 9 - radius), *point(9 + radius, 9 + radius)),
                -45,
                45,
                fill=color,
                width=stroke,
            )
    elif kind == "pin":
        line(7, 3, 13, 9, 16, 6, 10, 1, 7, 3)
        line(8, 5, 3, 7, 11, 15, 13, 9)
        line(7, 11, 2, 16)
    elif kind == "eye":
        line(1, 9, 4, 5.5, 7, 4, 11, 4, 14, 5.5, 17, 9, 14, 12.5, 11, 14, 7, 14, 4, 12.5, 1, 9)
        dot(9, 9, 2.75, solid=False)
    elif kind == "engine":
        box(4, 4, 14, 14)
        box(7.5, 7.5, 10.5, 10.5, 1)
        for edge, tip in ((4, 1.5), (14, 16.5)):
            for pin in (6.5, 11.5):
                line(pin, edge, pin, tip)
                line(edge, pin, tip, pin)
    elif kind == "display":
        box(1, 3, 17, 13)
        line(6, 16, 12, 16)
        line(9, 13, 9, 16)
    elif kind == "scroll":
        box(4, 1, 14, 17, 4.75)
        line(9, 4, 9, 7)
        line(4, 9, 14, 9)
    elif kind == "code":
        line(5, 4.5, 1, 9, 5, 13.5)
        line(13, 4.5, 17, 9, 13, 13.5)
        line(10.5, 3, 7.5, 15)
    elif kind == "feedback":
        draw.rounded_rectangle(
            (*point(1.7, 2), *point(16.3, 13)), radius=size * 0.17, outline=color, width=stroke
        )
        line(5.2, 13, 5.2, 16.3, 9.2, 13)
        for dx in (5.5, 9, 12.5):
            dot(dx, 7.5, 0.95)
    elif kind == "quit":
        draw.arc((*point(2, 2), *point(16, 16)), -60, 240, fill=color, width=stroke)
        line(9, 1.5, 9, 8)
