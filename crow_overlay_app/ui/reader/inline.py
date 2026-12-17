"""A click-through, per-pixel alpha layer for annotations next to captured code."""

from statistics import median

from PIL import Image, ImageChops, ImageColor, ImageDraw

from crow_overlay_app.config.language import ui
from crow_overlay_app.platform import win32
from crow_overlay_app.ui.core.drawing import AA, rounded
from crow_overlay_app.ui.core.theme import THEMES, ThemeTokens, font, tokens

grab_region = win32.grab_region


def draw_rgba(hwnd: int, image: Image.Image, left: int, top: int) -> None:
    """Keep platform diagnostics out of the reader's localized status text."""
    try:
        win32.draw_rgba(hwnd, image, left, top)
    except RuntimeError as exc:
        raise RuntimeError(ui("无法安全显示原位提示。")) from exc


def surroundings(area: win32.Rect, work: win32.Rect) -> list[win32.Rect]:
    """Four nonoverlapping surfaces keep native blur out of the selected text."""
    work_left, work_top, work_right, work_bottom = work
    x, y, right, bottom = area
    x, y, right, bottom = (
        max(work_left, x),
        max(work_top, y),
        min(work_right, right),
        min(work_bottom, bottom),
    )
    if x >= right or y >= bottom:
        return []
    bands = [
        (work_left, work_top, work_right, y),
        (work_left, bottom, work_right, work_bottom),
        (work_left, y, x, bottom),
        (right, y, work_right, bottom),
    ]
    return [rect for rect in bands if rect[0] < rect[2] and rect[1] < rect[3]]


def frost_color(snapshot: Image.Image) -> tuple[int, int, int, int]:
    sample = snapshot.convert("L")
    sample.thumbnail((96, 96))
    dark = median(sample.tobytes()) < 112
    palette = tokens(THEMES[int(dark)])
    tint = palette.shadow if dark else palette.frost
    return (*ImageColor.getrgb(tint), 105 if dark else 125)


class Focus:
    """DWM blurs the background locally. No extra desktop capture is needed."""

    def __init__(self):
        self.windows = []

    def hide(self) -> None:
        for hwnd in self.windows:
            win32.destroy_window(hwnd)
        self.windows.clear()

    def show(self, area: win32.Rect, color: tuple, behind: int) -> None:
        if self.windows:
            return
        work = win32.monitor_work_area(area)
        if work is None:
            return
        try:
            for x, y, r, b in surroundings(area, work):
                width, height = r - x, b - y
                hwnd = win32.layered_window(x, y, width, height, topmost=True)
                if not hwnd:
                    raise OSError()
                self.windows.append(hwnd)
                if not win32.set_capture(hwnd):
                    raise OSError()
                draw_rgba(hwnd, Image.new("RGBA", (width, height), color), x, y)
                win32.blur(hwnd)
                if not win32.place(hwnd, x, y, width, height, behind=behind):
                    raise OSError()
        except (MemoryError, OSError, RuntimeError, ValueError):
            self.hide()


class RegionChanged(RuntimeError):
    """The user has moved on since selecting the code."""


def changed(before: Image.Image, after: Image.Image) -> bool:
    """Allow a blinking caret, but dismiss annotations if text moves."""
    diff = ImageChops.difference(before, after)
    return sum(diff.histogram()[32:]) > 70


def moved(before: Image.Image, after: Image.Image, boxes: dict) -> bool:
    """Look at recognized glyphs, not the entire editor or adjacent panes."""
    diff = ImageChops.difference(before, after)
    for left, top, right, bottom in boxes.values():
        pixels = (right - left) * (bottom - top)
        # A narrow caret or one antialiased edge is not a scroll.
        if sum(diff.crop((left, top, right, bottom)).histogram()[40:]) > max(60, pixels * 0.045):
            return True
    return False


_OBSTRUCTION = bytes(255 if delta > 27 else 0 for delta in range(256))


def _available_width(
    gray: Image.Image, left: int, y: int, height: int, size: int
) -> tuple[int, bool]:
    """Find the first obstruction across the entire pill, including its padding."""
    band = gray.crop(
        (left, y - height // 2, min(left + size * 40, gray.width), y - height // 2 + height)
    )
    if band.width < 5:
        return 0, False
    base = median(band.crop((0, 0, 5, band.height)).tobytes())
    lower = int(base)
    delta = ImageChops.difference(band, Image.new("L", band.size, lower))
    if lower != base:
        # For a half-integer median the larger distance to its neighbours
        # is ceil(abs(pixel - base)), preserving the strict > 27 cutoff.
        upper_delta = ImageChops.difference(band, Image.new("L", band.size, lower + 1))
        delta = ImageChops.lighter(delta, upper_delta)
    obstruction = delta.point(_OBSTRUCTION).getbbox()
    end = obstruction[0] if obstruction else band.width
    return max(0, end - 5), base < 135


def _capsule(
    text: str, width: int, height: int, size: int, t: ThemeTokens, opacity: float
) -> Image.Image:
    """Draw a translucent local material, without blurring the code underneath."""
    face = font(size * AA)
    pad = max(4, round(size * 0.52))
    limit = (width - 2 * pad) * AA
    if face.getlength(text) > limit:
        low, high = 0, len(text)
        while low < high:
            mid = (low + high + 1) // 2
            if face.getlength(text[:mid] + "…") <= limit:
                low = mid
            else:
                high = mid - 1
        text = text[:low].rstrip() + "…"
    width = min(width, round(face.getlength(text) / AA) + 2 * pad)
    tile = Image.new("RGBA", (width * AA, height * AA))
    draw = ImageDraw.Draw(tile)
    right, bottom = tile.width - 1, tile.height - 1
    radius = tile.height // 2
    rounded(draw, (0, 0, right, bottom), radius, (*ImageColor.getrgb(t.note_bg), 205))
    draw.line(
        (radius, AA // 2, right - radius, AA // 2),
        fill=(*ImageColor.getrgb(t.specular), 230),
        width=AA,
    )
    left, top, _, base = face.getbbox(text)
    draw.text((pad * AA - left, (tile.height - base - top) // 2), text, fill=t.note, font=face)
    tile = tile.resize((width, height), Image.Resampling.LANCZOS)
    # Cap after resampling, including overshoot at an antialiased edge.
    alpha = min(1.0, max(0.0, opacity))
    tile.putalpha(tile.getchannel("A").point(lambda value: round(value * alpha)))
    return tile


def render(
    background: Image.Image, boxes: dict, comments: dict, prefix: str, opacity: float
) -> tuple[Image.Image, int]:
    """Fit native-size notes into empty space, aligned with physical OCR rows."""
    layer = Image.new("RGBA", background.size)
    if not boxes:
        return layer, 0
    gray = background.convert("L")
    heights = [b - y for _, y, _, b in boxes.values()]
    mids = sorted((y + b) // 2 for _, y, _, b in boxes.values())
    pitch = median(
        [b - a for a, b in zip(mids, mids[1:]) if b - a > 6] or [max(24, median(heights) * 1.35)]
    )
    size = max(10, min(40, round(min(pitch * 0.67, median(heights) * 0.94))))
    height = max(size + 2, min(round(pitch) - 1, round(size * 1.38)))
    previous_bottom = -1
    count = 0
    for line in sorted(comments):
        if line not in boxes:
            continue
        _, top, right, bottom = boxes[line]
        y = (top + bottom) // 2
        left = right + max(9, size)
        y0 = y - height // 2
        if (
            y0 < 0
            or y0 + height > gray.height
            or y0 <= previous_bottom
            or left + size * 5 > gray.width
        ):
            continue
        width, dark = _available_width(gray, left, y, height, size)
        if width < size * 5:
            continue
        tile = _capsule(
            prefix + comments[line], width, height, size, tokens(THEMES[int(dark)]), opacity
        )
        layer.paste(tile, (left, y0))
        previous_bottom = y0 + height - 1
        count += 1
    return layer, count


class Inline:
    def __init__(self, root):
        self.root = root
        self.focus = Focus()
        self.window = None
        self.timer = None
        self.on_change = None

    def hide(self) -> None:
        self.focus.hide()
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.window is not None:
            win32.destroy_window(self.window)
            self.window = None
        self.original = None
        self.footprint = None

    def show(
        self,
        area: win32.Rect,
        snapshot: Image.Image,
        boxes: dict,
        comments: dict,
        prefix: str,
        opacity: float,
        pending: bool = False,
    ) -> int:
        self.hide()
        self.area, self.tint = area, frost_color(snapshot)
        x, y, right, bottom = area
        origin, _, width, _ = win32.virtual_screen()
        screen_right = origin + width
        self.region = (x, y, min(screen_right, right + 540), bottom)
        view = grab_region(self.region)
        self.original = view.convert("L")
        if moved(snapshot, self.original.crop((0, 0, right - x, bottom - y)), boxes):
            raise RegionChanged(ui("原代码位置或内容已变化，请重新框选。"))
        self.boxes = boxes
        self.misses = 0
        image, count = render(view, boxes, comments, prefix, opacity)
        self.footprint = image.getchannel("A").point(lambda a: 255 if a else 0)
        if not count and not pending:
            raise RuntimeError(ui("行尾空间不足，请缩短选段或留出右侧空白。"))
        hwnd = win32.layered_window(x, y, image.width, image.height)
        if not hwnd:
            raise RuntimeError(ui("无法创建行尾注释。"))
        self.window = hwnd
        if not win32.set_capture(hwnd):
            raise RuntimeError(ui("系统无法排除透明图层，请在解读窗口中查看。"))
        draw_rgba(hwnd, image, x, y)
        win32.show_inactive(hwnd)
        if not win32.place(hwnd, x, y, image.width, image.height):
            raise RuntimeError(ui("无法定位行尾注释。"))
        if count:
            self.focus.show(self.area, self.tint, self.window)
        self.timer = self.root.after(220, self.check)
        return count

    def refresh(self, boxes: dict, comments: dict, prefix: str, opacity: float) -> int:
        if not self.window:
            return 0
        image, count = render(self.original, boxes, comments, prefix, opacity)
        if count:
            draw_rgba(self.window, image, *self.region[:2])
            self.footprint = image.getchannel("A").point(lambda a: 255 if a else 0)
            self.focus.show(self.area, self.tint, self.window)
        return count

    def check(self) -> None:
        self.timer = None
        try:
            current = grab_region(self.region).convert("L")
            # Only a sustained change under the code or drawn hints detaches
            # them. A blinking caret, minimap or animated sidebar is harmless.
            obstruction = ImageChops.difference(self.original, current)
            displaced = (
                moved(self.original, current, self.boxes)
                or sum(obstruction.histogram(self.footprint)[40:]) > 70
            )
            self.misses = self.misses + 1 if displaced else 0
            if self.misses < 2:
                self.timer = self.root.after(220, self.check)
                return
        except OSError:
            pass
        self.hide()
        if self.on_change:
            self.on_change()
