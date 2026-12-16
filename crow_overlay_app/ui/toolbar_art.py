"""Pillow artwork for the companion and card actions."""

import functools

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk

from crow_overlay_app.ui.theme import THEMES, palette

COLOR_KEY = "#ff00fe"
INK = "#161826"
MINT = "#63f5c1"
BLUE = "#335aff"
BAR_WIDTH = 554
BAR_HEIGHT = 62
CARD_GAP = 9
HOME_TOOLS = (
    ("bird", 65),
    ("single", 174),
    ("live", 319),
    ("code", 427),
    ("history", 469),
    ("menu", 509),
    ("close", BAR_WIDTH),
)
RUN_TOOLS = (
    ("bird", 60),
    ("lang", 196),
    ("swap", 239),
    ("retry", 310),
    ("pin", 367),
    ("code", 427),
    *HOME_TOOLS[-3:],
)


@functools.lru_cache(36)
def card_icon(name, color, fill):
    im = Image.new("RGB", (96, 90), fill)
    d = ImageDraw.Draw(im)

    def line(*points):
        d.line([(x * 3, y * 3) for x, y in points], fill=color, width=5, joint="curve")

    if name == "voice":
        line((6, 12), (10, 12), (15, 7), (15, 23), (10, 18), (6, 18), (6, 12))
        for r in (6, 10):
            d.arc(
                ((15 - r) * 3, (15 - r) * 3, (15 + r) * 3, (15 + r) * 3),
                -43,
                43,
                fill=color,
                width=5,
            )
    elif name == "pin":
        line((18, 6), (25, 13), (22, 14), (17, 19), (16, 23), (8, 15), (12, 14), (17, 9), (18, 6))
        line((12, 19), (6, 25))
    elif name == "copy":
        line((10, 18), (7, 18), (7, 7), (18, 7), (18, 10))
        d.rounded_rectangle((34, 33, 71, 70), radius=7, outline=color, width=5)
    else:
        line((10, 9), (22, 21))
        line((22, 9), (10, 21))
    return ImageTk.PhotoImage(im.resize((32, 30), Image.Resampling.LANCZOS))


@functools.lru_cache(18)
def bar_font(size, bold):
    return ImageFont.truetype("msyhbd.ttc" if bold else "msyh.ttc", size * 3)


@functools.lru_cache(40)
def toolbar_image(name, state, hot, over, lang, is_live, paused, fixed, status, available):
    # Paint at 3x for crisp shortcut caps and strokes on the transparent toolbar.
    p = palette(name)
    glass = name == THEMES[0]
    editor = name == THEMES[1]
    warm = name == THEMES[2]
    ink = p["ink"]
    mark = p["accent"]
    muted = p["mute"]
    w, h = BAR_WIDTH * 3, BAR_HEIGHT * 3
    light, shade = (
        ("#eef6ff", "#c9dfff")
        if glass
        else (("#252c30", "#171d21") if editor else ("#fffdf9", "#fff3e9"))
    )
    im = ImageOps.colorize(Image.linear_gradient("L").resize((w, h)), light, shade)
    d = ImageDraw.Draw(im)

    def box(a, b, c, e, r, fill, edge=None):
        d.rounded_rectangle((a * 3, b * 3, c * 3, e * 3), r * 3, fill=fill, outline=edge, width=3)

    def stroke(points, color, width=5):
        d.line([(x * 3, y * 3) for x, y in points], fill=color, width=width, joint="curve")

    def text(x, y, s, size=14, color=ink, bold=True):
        face = bar_font(size, bold)
        a, b, c, e = d.textbbox((0, 0), s, font=face)
        d.text((round(x * 3 - (a + c) / 2), round(y * 3 - (b + e) / 2)), s, fill=color, font=face)

    radius = 17 if editor else 30
    box(
        0.5,
        0.5,
        BAR_WIDTH - 1,
        BAR_HEIGHT - 1,
        radius,
        None,
        "#ffffff" if glass else "#68777c" if editor else "#eddfd5",
    )
    if editor:
        box(11, 10, 53, 52, 12, "#6ee5a1")
    if hot == "bird" and not editor:
        box(9, 8, 55, 54, 22, p["hover"])
    tools = HOME_TOOLS if state == "idle" else RUN_TOOLS
    bounds = {k: (a, b) for (_, a), (k, b) in zip((("", 0), *tools), tools)}
    if state == "idle":
        if glass:
            box(64, 10, 427, 52, 14, "#eaf2ff", "#f9fdff")
        for idx, (tool, label, keys) in enumerate(
            (
                ("single", "单次", "Alt X"),
                ("live", "实时", "Alt Shift X"),
                ("code", "代码", "Alt C"),
            )
        ):
            a, b = bounds[tool]
            center = (a + b) / 2
            if warm:
                box(a + 3, 11, b - 3, 51, 14, ("#deecdd", "#ffdfce", "#e8e2fa")[idx])
            if hot == tool:
                box(a + 3, 11, b - 3, 51, 12, p["hover"])
            if not warm and idx:
                stroke([(a, 20), (a, 42)], p["line"], 3)
            if tool == "code" and not available:
                text(center, 31, "代码解读", 14, muted)
                continue
            caps = keys.split() if warm else [keys]
            cap_widths = [
                round(bar_font(12 if warm else 13, False).getlength(key) / 3) + (9 if warm else 14)
                for key in caps
            ]
            x = center - (39 + sum(cap_widths) + 3 * (len(caps) - 1)) / 2
            text(x + 15, 31, label, 15)
            x += 39
            for key, size in zip(caps, cap_widths):
                box(
                    x,
                    19,
                    x + size,
                    44,
                    6,
                    "#30383d" if editor else "#fffdf9" if warm else "#d8e7ff",
                    "#657076" if editor else "#dfd5cf" if warm else "#ffffff",
                )
                text(x + size / 2, 31, key, 12 if warm else 13, ink, False)
                x += size + 3
    elif state == "pick":
        text(BAR_WIDTH / 2, 31, ("实时" if is_live else "单次") + "   ·   框住文字，松手开译", 15)
    else:
        for tool in ("lang", "swap", "retry", "pin", "code"):
            a, b = bounds[tool]
            if hot == tool or tool == "lang" or (tool == "pin" and fixed and over):
                box(a + 2, 12, b - 2, 50, 11, p["hover"] if hot == tool else p["tile"])
        text(119, 31, lang, 14, mark)
        stroke([(172, 29), (176, 33), (180, 29)], mark)
        for dy, sign in ((-4, 1), (4, -1)):
            end = 217 + sign * 9
            stroke(
                [(217 - sign * 9, 31 + dy), (end, 31 + dy), (end - sign * 4, 31 + dy - sign * 4)],
                mark,
            )
        if over:
            text(275, 31, ("继续" if paused else "暂停") if is_live else "重译", 14)
            text(339, 31, "已固定" if fixed else "固定", 13, mark if fixed else ink)
        elif status:
            text(303, 31, status, 13, muted, False)
        else:
            d.ellipse((784, 82, 808, 106), fill="#efab49" if paused else "#18b785")
            text(
                310,
                31,
                "已固定" if fixed else "已暂停" if paused else "实时" if is_live else "单次",
                13,
                muted,
            )
        text(397, 31, "代码", 14, ink if available else muted)
    for tool in ("history", "menu", "close"):
        if state == "pick" and tool != "close":
            continue
        a, b = bounds[tool]
        x = round((a + b) / 2)
        color = ink
        if hot == tool:
            box(x - 17, 14, x + 17, 48, 17, "#ffdbdf" if tool == "close" else p["hover"])
            if tool == "close":
                color = "#ad2c3b"
        elif warm:
            box(x - 16, 15, x + 16, 47, 16, "#eef1e7" if tool == "history" else "#f6ece5")
        if tool == "history":
            d.ellipse(((x - 9) * 3, 66, (x + 9) * 3, 120), outline=color, width=5)
            stroke([(x, 25), (x, 31), (x + 5, 34)], color)
        elif tool == "menu":
            for dx in (-6, 0, 6):
                d.ellipse(((x + dx) * 3 - 5, 88, (x + dx) * 3 + 5, 98), fill=color)
        else:
            stroke([(x - 6, 25), (x + 6, 37)], color, 6)
            stroke([(x + 6, 25), (x - 6, 37)], color, 6)
    im = im.resize((BAR_WIDTH, BAR_HEIGHT), Image.Resampling.LANCZOS)
    mask = Image.new("1", (BAR_WIDTH, BAR_HEIGHT))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, BAR_WIDTH - 1, BAR_HEIGHT - 1), radius, fill=1)
    im.putalpha(mask.convert("L"))
    return im


@functools.lru_cache(18)
def mascot(name, blink, mood):
    im = Image.new("RGBA", (174, 174))
    d = ImageDraw.Draw(im)
    fur = "#36302f" if name == THEMES[2] else "#252635"

    def oval(a, b, c, e, fill):
        d.ellipse((3 * a, 3 * b, 3 * c, 3 * e), fill=fill)

    oval(19, 6, 25, 17, fur)
    oval(24, 5, 31, 16, fur)
    oval(8, 11, 50, 50, fur)
    oval(6, 29, 15, 43, "#343442")
    oval(11, 32, 47, 50, fur)
    for x in (23, 39):
        if blink:
            d.line(((x - 4) * 3, 85, (x + 4) * 3, 85), fill="white", width=5)
        else:
            oval(x - 5, 22, x + 5, 33, "#fffefa")
            y = 23 if mood == "busy" else 26
            oval(x - 1, y, x + 4, y + 6, "#10111a")
    oval(16, 34, 21, 37, "#f4979c")
    oval(42, 33, 47, 36, "#f4979c")
    oval(28, 30, 35, 36, "#ffb73d")
    d.polygon([(84, 99), (108, 101), (94, 109)], fill="#ea9224")
    if mood == "busy":
        oval(41, 8, 50, 17, "#21bc86")
    if mood == "error":
        oval(41, 5, 53, 17, "#ffbd57")
        d.text((141, 32), "?", font=bar_font(11, True), anchor="mm", fill="#402701")
    return im.resize((54, 54), Image.Resampling.LANCZOS)


@functools.lru_cache(50)
def font(n):
    return ImageFont.truetype("msyhbd.ttc", n)
