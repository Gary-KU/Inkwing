"""Pillow artwork and matching hit regions for Crow's popup menus."""
from functools import lru_cache
from math import ceil

from PIL import Image, ImageDraw, ImageFont

from crow_overlay_app.ui.theme import THEMES


# Background, rim, divider, text, icons, secondary, highlight, tint,
# shortcut fill and outline, destructive action, inactive controls.
_COLORS = {
    THEMES[0]: ("#f8faff", "#c4d0df", "#dee5ee", "#182637", "#485c74", "#586b81",
                "#027459", "#dcf3ec", "#edf2f9", "#dbe3ef", "#b43043", "#8997a8"),
    THEMES[1]: ("#1c1f25", "#41464e", "#353940", "#f0f3f7", "#c2cbd4", "#a5b1be",
                "#78e9bb", "#233e37", "#272b32", "#3a4049", "#ff979d", "#728090"),
    THEMES[2]: ("#fffbf5", "#dcd5c9", "#e9e2d8", "#292b22", "#536450", "#636e5f",
                "#146b50", "#deefe3", "#f6f2e9", "#e7e1d5", "#b33a42", "#928f88"),
}


@lru_cache(64)
def _font(size, face="msyh.ttc"):
    return ImageFont.truetype(face, size)


def _icon(d, x, y, k, label, kind, color):
    """Outline glyphs on the same 20-unit grid, with rounded stroke ends."""
    def pt(a, b):
        return round(x + (a-10)*k), round(y + (b-10)*k)

    stroke = max(1, round(k*1.5))

    def line(*points):
        xy = [pt(*p) for p in points]
        d.line(xy, fill=color, width=stroke, joint="curve")
        r = (stroke-1)/2
        for a, b in (xy[0], xy[-1]):
            d.ellipse((a-r, b-r, a+r, b+r), fill=color)

    def box(a, b, r, s, radius=3):
        d.rounded_rectangle((*pt(a,b), *pt(r,s)), radius*k, outline=color, width=stroke)

    def circle(cx, cy, radius, fill=False):
        d.ellipse((*pt(cx-radius,cy-radius), *pt(cx+radius,cy+radius)),
                  outline=color, width=stroke, fill=color if fill else None)

    if kind == "back":
        line((12.5,4), (6.5,10), (12.5,16))
    elif label in THEMES:
        swatch = ("#c2d9ff", "#303d48", "#f8e2be")[THEMES.index(label)]
        d.ellipse((*pt(2,2), *pt(18,18)), fill=swatch, outline=color, width=max(1, round(k)))
    elif "单次" in label:
        for u,v in ((1,1), (1,-1), (-1,1), (-1,-1)):
            line((10+3*u,10+8*v), (10+8*u,10+8*v), (10+8*u,10+3*v))
        line((7,10), (13,10))
        line((10,7), (10,13))
    elif "实时" in label:
        line((1,10), (5,10), (8,3), (12,17), (15,10), (19,10))
    elif "引擎" in label:
        box(4,4,16,16)
        box(8,8,12,12,1)
        for edge, tip in ((4,1.5), (16,18.5)):
            for pin in (7,13):
                line((pin,edge), (pin,tip))
                line((edge,pin), (tip,pin))
    elif "显示" in label:
        box(1.5,3,18.5,15)
        line((6.5,18), (13.5,18))
        line((10,15), (10,18))
    elif "锁定滚动" in label:
        box(4.5,1.5,15.5,18.5,5.5)
        line((10,5),(10,8))
        line((4.5,10.5),(15.5,10.5))
    elif "无感模式" in label:
        line((2,11),(5,7),(10,5),(15,7),(18,11))
        line((2,11),(5,14),(10,16),(15,14),(18,11))
        circle(10,10.5,2.8)
    elif "截图" in label:
        line((2,7), (2,16), (18,16), (18,6), (14,6), (12.5,3.5),
             (7.5,3.5), (6,6), (2,6), (2,8))
        circle(10,10.7,3.3)
    elif "复制" in label:
        box(6.5,6.5,18,18,2.5)
        line((12.5,4), (12.5,3), (11,2), (4,2), (2,4), (2,11), (3,12.5), (4,12.5))
    elif "方向" in label or "→" in label or "互译" in label:
        line((2,6), (17,6), (13.5,2.5))
        line((18,14), (3,14), (6.5,17.5))
    elif "最近" in label or "历史" in label:
        d.arc((*pt(2,2), *pt(18,18)), 175, 505, fill=color, width=stroke)
        line((2,5), (2,10), (6.5,10))
        line((10,5.5), (10,10), (13,12))
    elif "代码" in label:
        line((5.5,5), (1,10), (5.5,15))
        line((14.5,5), (19,10), (14.5,15))
        line((11.5,3), (8.5,17))
    elif "外观" in label:
        circle(10,10,8)
        d.pieslice((*pt(4,4), *pt(16,16)), 90, 270, fill=color)
    elif "结束" in label or "关闭" in label:
        circle(10,10,8)
        line((7.5,7.5), (12.5,12.5))
        line((7.5,12.5), (12.5,7.5))
    elif "退出" in label:
        d.arc((*pt(2,2.5), *pt(18,18.5)), -60, 240, fill=color, width=stroke)
        line((10,1.5), (10,9))
    elif kind != "radio":
        circle(10,10,2,True)


def render(rows, theme, hover=-1, title="", scale=1.0):
    """Return an RGBA image and pixel boxes with exclusive right/bottom edges."""
    bg,rim,rule,ink,icon,muted,accent,tint,key,edge,danger,disabled = _COLORS.get(theme, _COLORS[THEMES[0]])
    dark = theme == THEMES[1]
    aa = 3
    scale = max(.5, float(scale))
    unit = scale*aa

    def px(n):
        return round(n*unit)

    def coords(*values):
        return tuple(px(v) for v in values)

    regular, strong = _font(px(14)), _font(px(14), "msyhbd.ttc")
    caption, keys = _font(px(12)), _font(px(12), "segoeui.ttf")
    metrics = []
    width = 296
    height = 7
    for row in rows:
        kind = row.get("kind", "command")
        label, detail = row.get("label") or "", row.get("detail") or ""
        shortcut = row.get("shortcut") or ""
        caps = [(s, max(20, ceil(keys.getlength(s)/unit)+12))
                for s in map(str.strip, shortcut.split("+")) if s]
        right = sum(w+4 for _, w in caps) if caps else 36 if kind == "check" else 20 if kind in ("cascade", "radio") else 0
        if detail:
            right += ceil(caption.getlength(detail)/unit)+6
        font = strong if kind == "back" else regular
        width = max(width, ceil(font.getlength(label)/unit)+right+(62 if kind == "radio" else 80))
        size = 11 if kind == "separator" else 38 if kind == "back" else 33
        metrics.append((height, height+size, kind, font, caps, label, detail))
        height += size
    height += 7
    target = (round(width*scale), round(height*scale))
    w, h = (n*aa for n in target)
    image = Image.new("RGBA", (w,h))
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((0,0,w-1,h-1), px(17), fill=bg, outline=rim, width=max(1, px(1)))

    def text(x, y, s, font, color, align="l"):
        left,top,right,bottom = font.getbbox(s)
        offset = {"l": left, "r": right, "c": (left+right)/2}[align]
        d.text((round(px(x)-offset), round(px(y)-(top+bottom)/2)), s, font=font, fill=color)

    hits = []
    for n, (top,bottom,kind,font,caps,label,detail) in enumerate(metrics):
        row = rows[n]
        mid = (top+bottom)/2
        if kind == "separator":
            d.line(coords(17,mid,width-17,mid), fill=rule, width=max(1,px(1)))
            hits.append(None)
            continue
        hits.append(tuple(round(v*scale) for v in (7,top,width-7,bottom)))
        selected = row.get("selected",False)
        off = row.get("disabled",False)
        hot = not off and hover == n
        warn = kind == "danger" or label.startswith("退出")
        if hot or (kind == "radio" and selected):
            fill = ("#412a32" if dark else "#ffeaeb") if warn else key if kind == "radio" and not selected else tint
            d.rounded_rectangle(coords(7,top+1,width-7,bottom-1), px(9), fill=fill)
        fg = disabled if off else danger if warn else accent if (hot and kind!="radio") or (kind=="radio" and selected) else ink
        color = fg if off or warn or hot or selected else icon
        _icon(d, px(27), px(mid), unit*.94, label, kind, color)
        indent = 20 if kind == "radio" and label not in THEMES and "→" not in label and "互译" not in label else 47
        text(indent,mid,label,font,fg)
        if kind == "back" and n+1 < len(metrics) and metrics[n+1][2] != "separator":
            d.line(coords(17,bottom,width-17,bottom), fill=rule, width=max(1,px(1)))
        end = width-19
        if caps:
            for s, size in reversed(caps):
                d.rounded_rectangle(coords(end-size,mid-10,end,mid+10), px(5),
                                    fill=key, outline=edge, width=max(1,px(.8)))
                text(end-size/2,mid,s,keys,disabled if off else muted,"c")
                end -= size+4
        elif kind == "check":
            track = disabled if off or not selected else accent
            d.rounded_rectangle(coords(end-32,mid-9,end,mid+9), px(9), fill=track)
            cx = end-9 if selected else end-23
            d.ellipse(coords(cx-6.5,mid-6.5,cx+6.5,mid+6.5),
                      fill="#133229" if selected and dark and not off else "#ffffff")
            end -= 36
        elif kind == "cascade":
            d.line(coords(end-6,mid-4,end-2,mid,end-6,mid+4), fill=accent if hot else muted,
                   width=max(1,px(1.5)), joint="curve")
            end -= 20
        elif kind == "radio" and selected:
            d.line(coords(end-13,mid,end-9,mid+4,end-1,mid-5), fill=fg,
                   width=max(1,px(2)), joint="curve")
            end -= 20
        if detail:
            text(end-2,mid,detail,caption,disabled if off else accent if hot else muted,"r")
    image = image.resize(target,Image.Resampling.LANCZOS)
    # Tk uses a color key for the popup. Half-transparent corners would
    # otherwise composite with that key and leave a bright fringe.
    image.putalpha(image.getchannel("A").point(lambda a: 255 if a >= 128 else 0))
    return image, hits
