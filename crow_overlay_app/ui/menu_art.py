"""Pillow menu layout. The same logical rows drive rendering and hit testing."""

from dataclasses import dataclass
from math import ceil

from PIL import Image, ImageDraw, ImageFont

from crow_overlay_app.config.language import ui
from crow_overlay_app.ui.drawing import AA, Box, draw_icon, draw_toggle, rounded
from crow_overlay_app.ui.theme import (
    THEMES,
    ThemeTokens,
    blend,
    font,
    menu_font,
    px,
    tokens,
)

_ICONS = {
    "单次翻译": "single",
    "实时翻译": "live",
    "代码解读": "code",
    "固定位置": "pin",
    "翻译引擎": "engine",
    "翻译方向": "swap",
    "显示模式": "display",
    "原位无感模式": "eye",
    "框选后锁定滚动": "scroll",
    "截图时保留翻译": "capture",
    "复制译文": "copy",
    "最近翻译": "history",
    "外观": "appearance",
    "结束本次": "close",
    "退出墨翎": "quit",
    "交换翻译方向": "swap",
}


@dataclass(frozen=True, slots=True)
class _Row:
    top: int
    bottom: int
    kind: str
    label: str
    detail: str
    icon: str
    keys: tuple[tuple[str, int], ...]
    selected: bool
    disabled: bool


def _symbol_name(row: dict, label: str, kind: str) -> str:
    if kind == "back":
        return "prev"
    if label in THEMES:
        return "swatch"
    if "→" in label or "互译" in label:
        return "swap"
    return row.get("icon") or _ICONS.get(label, "")


def _layout(
    rows: list[dict], style_tokens: ThemeTokens, unit: float
) -> tuple[int, int, list[_Row]]:
    width = style_tokens.size.menu_width
    height = style_tokens.space.sm
    caption = font(px(style_tokens.type.caption, unit))
    result = []
    for row in rows:
        kind = row.get("kind", "command")
        label, detail = row.get("label") or "", row.get("detail") or ""
        icon = "" if row.get("literal") else _symbol_name(row, label, kind)
        detail = ui(detail)
        display_label = label if row.get("literal") else ui(label)
        face = menu_font(display_label, px(style_tokens.type.body, unit), kind == "back")
        keys = tuple(
            (key, max(20, ceil(caption.getlength(key) / unit) + style_tokens.space.md))
            for key in map(str.strip, (row.get("shortcut") or "").split("+"))
            if key
        )
        if keys:
            right = sum(key_width + style_tokens.space.xs for _, key_width in keys)
        elif kind == "check":
            right = style_tokens.size.toggle_width
        elif kind in ("cascade", "radio"):
            right = style_tokens.size.icon
        else:
            right = 0
        if detail:
            detail_font = menu_font(detail, px(style_tokens.type.caption, unit))
            right += ceil(detail_font.getlength(detail) / unit) + style_tokens.space.sm
        left = style_tokens.size.icon + style_tokens.space.md if icon else 0
        width = max(
            width,
            ceil(face.getlength(display_label) / unit)
            + left
            + right
            + 2 * style_tokens.space.xl
            + style_tokens.space.md,
        )
        row_height = {
            "separator": style_tokens.size.menu_separator,
            "back": style_tokens.size.menu_back,
        }.get(kind, style_tokens.size.menu_row)
        result.append(
            _Row(
                height,
                height + row_height,
                kind,
                label if icon == "swatch" else display_label,
                detail,
                icon,
                keys,
                bool(row.get("selected")),
                bool(row.get("disabled")),
            )
        )
        height += row_height
    return width, height + style_tokens.space.sm, result


def render(
    rows: list[dict], theme: str, hover: int = -1, title: str = "", scale: float = 1.0
) -> tuple[Image.Image, list[Box | None]]:
    """Return artwork and exclusive hit boxes. Separators are never interactive."""
    style_tokens = tokens(theme)
    scale = max(0.5, float(scale))
    unit = scale * AA
    width, height, layout = _layout(rows, style_tokens, unit)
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
    inset = style_tokens.space.sm
    margin = style_tokens.space.lg
    icon_size = style_tokens.size.icon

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
            if row.icon == "swatch":
                draw.ellipse(
                    coords(x + 1, center_y - 8, x + 17, center_y + 8),
                    fill=tokens(row.label).swatch,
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
            x += icon_size + style_tokens.space.md
        face = menu_font(row.label, px(style_tokens.type.body, unit), row.kind == "back")
        draw_text(x, center_y, ui(row.label) if row.icon == "swatch" else row.label, face, ink)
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
                end - style_tokens.space.sm,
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
