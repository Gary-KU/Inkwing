"""Pillow menu layout. The same logical rows drive rendering and hit testing."""

from dataclasses import dataclass
from math import ceil

from PIL import Image, ImageDraw

from crow_overlay_app.ui.drawing import AA, Box, draw_icon, draw_toggle, rounded
from crow_overlay_app.ui.theme import THEMES, ThemeTokens, blend, font, px, tokens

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
    "退出小乌鸦": "quit",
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


def _layout(rows: list[dict], t: ThemeTokens, unit: float) -> tuple[int, int, list[_Row]]:
    width = t.size.menu_width
    height = t.space.sm
    caption = font(px(t.type.caption, unit))
    result = []
    for row in rows:
        kind = row.get("kind", "command")
        label, detail = row.get("label") or "", row.get("detail") or ""
        icon = _symbol_name(row, label, kind)
        face = font(px(t.type.body, unit), kind == "back")
        keys = tuple(
            (key, max(20, ceil(caption.getlength(key) / unit) + t.space.md))
            for key in map(str.strip, (row.get("shortcut") or "").split("+"))
            if key
        )
        if keys:
            right = sum(width + t.space.xs for _, width in keys)
        elif kind == "check":
            right = t.size.toggle_width
        elif kind in ("cascade", "radio"):
            right = t.size.icon
        else:
            right = 0
        if detail:
            right += ceil(caption.getlength(detail) / unit) + t.space.sm
        left = t.size.icon + t.space.md if icon else 0
        width = max(
            width, ceil(face.getlength(label) / unit) + left + right + 2 * t.space.xl + t.space.md
        )
        row_height = {"separator": t.size.menu_separator, "back": t.size.menu_back}.get(
            kind, t.size.menu_row
        )
        result.append(
            _Row(
                height,
                height + row_height,
                kind,
                label,
                detail,
                icon,
                keys,
                bool(row.get("selected")),
                bool(row.get("disabled")),
            )
        )
        height += row_height
    return width, height + t.space.sm, result


def render(rows, theme, hover=-1, title="", scale=1.0) -> tuple[Image.Image, list[Box | None]]:
    """Return artwork and exclusive hit boxes. Separators are never interactive."""
    t = tokens(theme)
    scale = max(0.5, float(scale))
    unit = scale * AA
    width, height, layout = _layout(rows, t, unit)
    target = px(width, scale), px(height, scale)
    w, h = target[0] * AA, target[1] * AA
    image = Image.new("RGBA", (w, h))
    draw = ImageDraw.Draw(image)
    stroke = max(1, round(unit))
    radius = px(t.radius.menu, unit)
    rounded(draw, (0, 0, w - 1, h - 1), radius, t.paper, t.line, stroke)
    draw.line((radius, 0, w - radius, 0), fill=t.specular, width=stroke)
    caption = font(px(t.type.caption, unit))
    hits = []
    inset = t.space.sm
    margin = t.space.lg
    icon_size = t.size.icon

    def coords(*values):
        return tuple(px(value, unit) for value in values)

    def draw_text(x, y, label, face, color, align="l"):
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
        mid = (top + bottom) / 2
        if row.kind == "separator":
            draw.line(coords(margin, mid, width - margin, mid), fill=t.line, width=stroke)
            hits.append(None)
            continue
        hits.append(tuple(px(value, scale) for value in (inset, top, width - inset, bottom)))
        hot = hover == index and not row.disabled
        danger = row.kind == "danger"
        selected = row.kind == "radio" and row.selected
        if hot or selected:
            fill = t.danger_bg if danger else t.hover if hot else blend(t.paper, t.accent, 0.09)
            rounded(
                draw, coords(inset, top + 1, width - inset, bottom - 1), t.radius.field * unit, fill
            )
        ink = (
            t.disabled if row.disabled else t.danger if danger else t.accent if selected else t.ink
        )
        icon_color = ink if row.disabled or danger or selected else t.accent if hot else t.mute
        x = margin
        if row.icon:
            if row.icon == "swatch":
                draw.ellipse(
                    coords(x + 1, mid - 8, x + 17, mid + 8),
                    fill=tokens(row.label).swatch,
                    outline=t.line,
                    width=stroke,
                )
            else:
                draw_icon(
                    draw,
                    row.icon,
                    x * unit,
                    (mid - icon_size / 2) * unit,
                    icon_color,
                    size=icon_size * unit,
                )
            x += icon_size + t.space.md
        face = font(px(t.type.body, unit), row.kind == "back")
        draw_text(x, mid, row.label, face, ink)
        end = width - margin
        if row.keys:
            for label, size in reversed(row.keys):
                rounded(
                    draw, coords(end - size, mid - 10, end, mid + 10), unit * 5, t.well_on(t.paper)
                )
                draw_text(
                    end - size / 2, mid, label, caption, t.disabled if row.disabled else t.mute, "c"
                )
                end -= size + t.space.xs
        elif row.kind == "check":
            end -= t.size.toggle_width
            draw_toggle(
                draw,
                end * unit,
                (mid - t.size.toggle_height / 2) * unit,
                row.selected and not row.disabled,
                t,
                scale=unit,
            )
        elif row.kind == "cascade" or selected:
            end -= icon_size
            draw_icon(
                draw,
                "next" if row.kind == "cascade" else "check",
                end * unit,
                (mid - icon_size / 2) * unit,
                icon_color,
                size=icon_size * unit,
            )
        if row.detail:
            draw_text(
                end - t.space.sm,
                mid,
                row.detail,
                caption,
                t.disabled if row.disabled else t.mute,
                "r",
            )

    image = image.resize(target, Image.Resampling.LANCZOS)
    # Tk color keys must see fully transparent outer corners.
    image.putalpha(image.getchannel("A").point(lambda alpha: 255 if alpha >= 128 else 0))
    return image, hits
