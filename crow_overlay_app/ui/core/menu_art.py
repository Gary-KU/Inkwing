"""Resolve each menu key once, then measure, draw and hit-test the same text."""

from dataclasses import dataclass
from math import ceil

from PIL import Image, ImageDraw, ImageFont

from crow_overlay_app.config.language import ui
from crow_overlay_app.ui.core.drawing import AA, Box, draw_icon, draw_toggle, rounded
from crow_overlay_app.ui.core.theme import (
    ThemeTokens,
    blend,
    font,
    menu_font,
    px,
    tokens,
)


@dataclass(frozen=True, slots=True)
class _Metrics:
    min_width: int
    row: int
    back: int
    separator: int
    inset: int
    margin: int
    gap: int
    detail_gap: int
    icon: int
    body: int


def _metrics(t: ThemeTokens, compact: bool) -> _Metrics:
    return _Metrics(
        min_width=158 if compact else t.size.menu_width,
        row=31 if compact else t.size.menu_row,
        back=31 if compact else t.size.menu_back,
        separator=t.size.menu_separator,
        inset=t.space.xs if compact else 5,
        margin=10 if compact else t.space.md,
        gap=5 if compact else 7,
        detail_gap=t.space.xs,
        icon=16,
        body=t.type.small,
    )


@dataclass(frozen=True, slots=True)
class _Row:
    top: int
    bottom: int
    kind: str
    label: str
    detail: str
    icon: str
    swatch: str
    keys: tuple[tuple[str, int], ...]
    selected: bool
    disabled: bool
    stacked: bool


def _text(row: dict, field: str) -> str:
    """Translate static keys with arguments. Literal user text is always opaque."""
    key = row.get(field) or ""
    if not key or row.get("literal" if field == "label" else "detail_literal"):
        return key
    return ui(key, *row.get(field + "_args", ()))


def _width(face: ImageFont.FreeTypeFont, text: str, unit: float) -> int:
    left, _, right, _ = face.getbbox(text)
    return ceil((right - left) / unit)


def _fit(face: ImageFont.FreeTypeFont, text: str, unit: float, budget: int) -> str:
    """Abbreviate only the drawn text. Keep both ends of custom model IDs."""
    if len(text) <= 256 and _width(face, text, unit) <= budget:
        return text
    low, high = 0, min(len(text), 256)
    while low < high:
        n = (low + high + 1) // 2
        part = text[:(n + 1) // 2] + "…" + text[len(text) - n // 2:]
        if _width(face, part, unit) <= budget:
            low = n
        else:
            high = n - 1
    return text[:(low + 1) // 2] + "…" + text[len(text) - low // 2:]


def _layout(
    rows: list[dict], style_tokens: ThemeTokens, unit: float, *, compact: bool = False,
    max_width: int | None = None,
) -> tuple[int, int, list[_Row]]:
    metrics = _metrics(style_tokens, compact)
    limit = min(max_width or style_tokens.size.menu_max_width, style_tokens.size.menu_max_width)
    width = min(metrics.min_width, limit)
    padding = 2 * metrics.margin
    height = metrics.inset
    caption = font(px(style_tokens.type.caption, unit))
    result = []
    for row in rows:
        kind = row.get("kind", "command")
        label, detail = _text(row, "label"), _text(row, "detail")
        icon = row.get("icon") or ""
        swatch = tokens(row["label"]).swatch if icon == "swatch" else ""
        face = menu_font(label, px(metrics.body, unit), kind == "back")
        keys = tuple(
            (key, max(20, _width(caption, key, unit) + style_tokens.space.md))
            for key in map(str.strip, (row.get("shortcut") or "").split("+"))
            if key
        )
        if keys:
            right = sum(key_width + style_tokens.space.xs for _, key_width in keys)
        elif kind == "check":
            right = style_tokens.size.toggle_width
        elif kind in ("cascade", "radio"):
            right = metrics.icon
        else:
            right = 0
        left = metrics.icon + metrics.gap if icon else 0
        outer = left + right + padding + metrics.gap
        budget = max(1, limit - outer)
        label = _fit(face, label, unit, budget)
        text_width = _width(face, label, unit)
        stacked = False
        if detail:
            detail_font = menu_font(detail, px(style_tokens.type.caption, unit))
            detail = _fit(detail_font, detail, unit, budget)
            detail_width = _width(detail_font, detail, unit)
            inline = text_width + detail_width + metrics.detail_gap
            stacked = inline > budget
            text_width = max(text_width, detail_width) if stacked else inline
        width = max(width, outer + text_width)
        row_height = {
            "separator": metrics.separator,
            "back": metrics.back,
        }.get(kind, metrics.row)
        if stacked:
            row_height += style_tokens.type.caption + metrics.detail_gap
        result.append(
            _Row(
                height,
                height + row_height,
                kind,
                label,
                detail,
                icon,
                swatch,
                keys,
                bool(row.get("selected")),
                bool(row.get("disabled")),
                stacked,
            )
        )
        height += row_height
    return width, height + metrics.inset, result


def pages(
    rows: list[dict], theme: str, scale: float, width: int, height: int, *, compact: bool
) -> list[list[dict]]:
    """Split oversized menus before rasterization, keeping the back row on each page."""
    style = tokens(theme)
    m = _metrics(style, compact)
    if 2 * m.inset + len(rows) * (max(m.back, m.row) + style.type.caption + m.detail_gap) <= height:
        return [rows]
    _, total, measured = _layout(rows, style, scale * AA, compact=compact, max_width=width)
    if total <= height:
        return [rows]

    start = 0
    if measured[0].kind == "back":
        start = 2 if len(rows) > 1 and measured[1].kind == "separator" else 1
    header = rows[:start]
    # Reserve space for both directions. A separator never starts or ends a page.
    budget = height - 2 * m.inset - 2 * m.row
    if start:
        budget -= measured[start - 1].bottom - m.inset
    groups: list[list[dict]] = []
    block: list[dict] = []
    used = 0
    for row, item in zip(rows[start:], measured[start:]):
        size = item.bottom - item.top
        if block and used + size > budget:
            if block[-1].get("kind") == "separator":
                block.pop()
            groups.append(block)
            block, used = [], 0
        if not block and item.kind == "separator":
            continue
        block.append(row)
        used += size
    if block:
        groups.append(block)
    if len(groups) < 2:
        return [rows]
    result = []
    for number, group in enumerate(groups, 1):
        current = header.copy()
        counter = dict(kind="page", detail=f"{number}/{len(groups)}", detail_literal=True)
        if number > 1:
            current.append(dict(counter, label="上一页", icon="prev", step=-1))
        current.extend(group)
        if number < len(groups):
            current.append(dict(counter, label="下一页", icon="next", step=1))
        result.append(current)
    return result


def render(
    rows: list[dict],
    theme: str,
    hover: int = -1,
    title: str = "",
    scale: float = 1.0,
    *,
    compact: bool = False,
    max_width: int | None = None,
) -> tuple[Image.Image, list[Box | None]]:
    """Render rows with explicit icons and exclusive hit boxes.

    label/detail are message keys. Pass label_args/detail_args for interpolation,
    or literal/detail_literal to display opaque text, such as model names.
    """
    style_tokens = tokens(theme)
    metrics = _metrics(style_tokens, compact)
    scale = max(0.5, float(scale))
    unit = scale * AA
    width, height, layout = _layout(
        rows, style_tokens, unit, compact=compact, max_width=max_width
    )
    target = px(width, scale), px(height, scale)
    image_width, image_height = target[0] * AA, target[1] * AA
    image = Image.new("RGBA", (image_width, image_height))
    draw = ImageDraw.Draw(image)
    stroke = max(1, round(unit))
    radius = px(style_tokens.radius.menu, unit)
    rounded(
        draw,
        (0, 0, image_width - 1, image_height - 1),
        radius,
        style_tokens.paper,
        style_tokens.line,
        stroke,
    )
    draw.line((radius, 0, image_width - radius, 0), fill=style_tokens.specular, width=stroke)
    caption = font(px(style_tokens.type.caption, unit))
    hits = []
    inset, margin, icon_size = metrics.inset, metrics.margin, metrics.icon

    def coords(*values: float) -> tuple[int, ...]:
        return tuple(px(value, unit) for value in values)

    def draw_text(
        x: float,
        y: float,
        label: str,
        face: ImageFont.FreeTypeFont,
        color: str,
        align: str = "l",
    ) -> None:
        left, top, right, bottom = face.getbbox(label)
        offset = {"l": left, "r": right, "c": (left + right) / 2}[align]
        draw.text(
            (round(x * unit - offset), round(y * unit - (top + bottom) / 2)),
            label,
            font=face,
            fill=color,
        )

    for index, row in enumerate(layout):
        top, bottom = row.top, row.bottom
        center_y = (top + bottom) / 2
        if row.kind == "separator":
            draw.line(
                coords(margin, center_y, width - margin, center_y),
                fill=style_tokens.line,
                width=stroke,
            )
            hits.append(None)
            continue
        hits.append(tuple(px(value, scale) for value in (inset, top, width - inset, bottom)))
        hot = hover == index and not row.disabled
        danger = row.kind == "danger"
        selected = row.kind == "radio" and row.selected
        if hot or selected:
            fill = (
                style_tokens.danger_bg
                if danger
                else style_tokens.hover
                if hot
                else blend(style_tokens.paper, style_tokens.accent, 0.09)
            )
            rounded(
                draw,
                coords(inset, top + 1, width - inset, bottom - 1),
                style_tokens.radius.field * unit,
                fill,
            )
        ink = (
            style_tokens.disabled
            if row.disabled
            else style_tokens.danger
            if danger
            else style_tokens.accent
            if selected
            else style_tokens.ink
        )
        icon_color = (
            ink
            if row.disabled or danger or selected
            else style_tokens.accent
            if hot
            else style_tokens.mute
        )
        x = margin
        if row.icon:
            if row.swatch:
                radius = icon_size / 2 - 1
                draw.ellipse(
                    coords(x + 1, center_y - radius, x + icon_size - 1, center_y + radius),
                    fill=row.swatch,
                    outline=style_tokens.line,
                    width=stroke,
                )
            else:
                draw_icon(
                    draw,
                    row.icon,
                    x * unit,
                    (center_y - icon_size / 2) * unit,
                    icon_color,
                    size=icon_size * unit,
                )
            x += icon_size + metrics.gap
        face = menu_font(row.label, px(metrics.body, unit), row.kind == "back")
        draw_text(x, center_y - 8 if row.stacked else center_y, row.label, face, ink)
        end = width - margin
        if row.keys:
            for label, size in reversed(row.keys):
                rounded(
                    draw,
                    coords(end - size, center_y - 10, end, center_y + 10),
                    unit * 5,
                    style_tokens.well_on(style_tokens.paper),
                )
                draw_text(
                    end - size / 2,
                    center_y,
                    label,
                    caption,
                    style_tokens.disabled if row.disabled else style_tokens.mute,
                    "c",
                )
                end -= size + style_tokens.space.xs
        elif row.kind == "check":
            end -= style_tokens.size.toggle_width
            draw_toggle(
                draw,
                end * unit,
                (center_y - style_tokens.size.toggle_height / 2) * unit,
                row.selected and not row.disabled,
                style_tokens,
                scale=unit,
            )
        elif row.kind == "cascade" or selected:
            end -= icon_size
            draw_icon(
                draw,
                "next" if row.kind == "cascade" else "check",
                end * unit,
                (center_y - icon_size / 2) * unit,
                icon_color,
                size=icon_size * unit,
            )
        if row.detail:
            draw_text(
                x if row.stacked else end - metrics.detail_gap,
                center_y + 8 if row.stacked else center_y,
                row.detail,
                menu_font(row.detail, px(style_tokens.type.caption, unit)),
                style_tokens.disabled if row.disabled else style_tokens.mute,
                "l" if row.stacked else "r",
            )

    image = image.resize(target, Image.Resampling.LANCZOS)
    # Tk color keys must see fully transparent outer corners.
    image.putalpha(image.getchannel("A").point(lambda alpha: 255 if alpha >= 128 else 0))
    return image, hits
