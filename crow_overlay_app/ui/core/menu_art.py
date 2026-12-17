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
        separator=7 if compact else t.size.menu_separator,
        inset=t.space.xs if compact else t.space.sm,
        margin=10 if compact else t.space.lg,
        gap=5 if compact else t.space.md,
        detail_gap=t.space.xs if compact else t.space.sm,
        icon=16 if compact else t.size.icon,
        body=t.type.small if compact else t.type.body,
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


def _text(row: dict, field: str) -> str:
    """Translate static keys with arguments. Literal user text is always opaque."""
    key = row.get(field) or ""
    if not key or row.get("literal" if field == "label" else "detail_literal"):
        return key
    return ui(key, *row.get(field + "_args", ()))


def _width(face: ImageFont.FreeTypeFont, text: str, unit: float) -> int:
    left, _, right, _ = face.getbbox(text)
    return ceil((right - left) / unit)


def _layout(
    rows: list[dict], style_tokens: ThemeTokens, unit: float, *, compact: bool = False
) -> tuple[int, int, list[_Row]]:
    metrics = _metrics(style_tokens, compact)
    width = metrics.min_width
    padding = 2 * (metrics.margin if compact else style_tokens.space.xl)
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
        if detail:
            detail_font = menu_font(detail, px(style_tokens.type.caption, unit))
            right += _width(detail_font, detail, unit) + metrics.detail_gap
        left = metrics.icon + metrics.gap if icon else 0
        width = max(
            width,
            _width(face, label, unit) + left + right + padding + metrics.gap,
        )
        row_height = {
            "separator": metrics.separator,
            "back": metrics.back,
        }.get(kind, metrics.row)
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
            )
        )
        height += row_height
    return width, height + metrics.inset, result


def render(
    rows: list[dict],
    theme: str,
    hover: int = -1,
    title: str = "",
    scale: float = 1.0,
    *,
    compact: bool = False,
) -> tuple[Image.Image, list[Box | None]]:
    """Render rows with explicit icons and exclusive hit boxes.

    label/detail are message keys. Pass label_args/detail_args for interpolation,
    or literal/detail_literal to display opaque text, such as model names.
    """
    style_tokens = tokens(theme)
    metrics = _metrics(style_tokens, compact)
    scale = max(0.5, float(scale))
    unit = scale * AA
    width, height, layout = _layout(rows, style_tokens, unit, compact=compact)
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
        draw_text(x, center_y, row.label, face, ink)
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
                end - metrics.detail_gap,
                center_y,
                row.detail,
                menu_font(row.detail, px(style_tokens.type.caption, unit)),
                style_tokens.disabled if row.disabled else style_tokens.mute,
                "r",
            )

    image = image.resize(target, Image.Resampling.LANCZOS)
    # Tk color keys must see fully transparent outer corners.
    image.putalpha(image.getchannel("A").point(lambda alpha: 255 if alpha >= 128 else 0))
    return image, hits
