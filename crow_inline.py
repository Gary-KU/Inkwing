"""A click-through, per-pixel alpha layer for annotations next to captured code."""
import ctypes as c
from ctypes import wintypes as w
from statistics import median

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageGrab

user = c.windll.user32
gdi = c.windll.gdi32
gdi.CreateCompatibleDC.restype = gdi.SelectObject.restype = gdi.CreateDIBSection.restype = w.HANDLE
user.CreateWindowExW.restype = w.HWND
user.GetDC.restype = w.HDC
user.MonitorFromRect.restype = w.HANDLE


class _Monitor(c.Structure):
    _fields_ = [("size", w.DWORD), ("screen", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


class _Composition(c.Structure):
    _fields_ = [("attribute", c.c_int), ("data", c.c_void_p), ("size", c.c_size_t)]


def surroundings(area, work):
    """Four nonoverlapping surfaces keep native blur out of the selected text."""
    l, t, r, b = work
    x, y, right, bottom = area
    x, y, right, bottom = max(l,x), max(t,y), min(r,right), min(b,bottom)
    if x >= right or y >= bottom:
        return []
    bands = [(l,t,r,y), (l,bottom,r,b), (l,y,x,bottom), (right,y,r,bottom)]
    return [rect for rect in bands if rect[0] < rect[2] and rect[1] < rect[3]]


def frost_color(snapshot):
    sample = snapshot.convert("L")
    sample.thumbnail((96,96))
    return (7,11,18,105) if median(sample.tobytes()) < 112 else (249,251,255,125)


class Focus:
    """DWM blurs the background locally. No extra desktop capture is needed."""
    def __init__(self):
        self.windows = []

    def hide(self):
        for hwnd in self.windows:
            user.DestroyWindow(hwnd)
        self.windows.clear()

    def show(self, area, color, behind):
        if self.windows:
            return
        info = _Monitor()
        info.size = c.sizeof(info)
        monitor = w.HANDLE(user.MonitorFromRect(c.byref(w.RECT(*area)), 2))
        if not user.GetMonitorInfoW(monitor, c.byref(info)):
            return
        box = info.work
        try:
            for x,y,r,b in surroundings(area, (box.left,box.top,box.right,box.bottom)):
                width, height = r-x, b-y
                hwnd = w.HWND(user.CreateWindowExW(0x080800A8, "STATIC", None, 0x80000000,
                                                   x, y, width, height, None, None, None, None))
                if not hwnd:
                    raise OSError()
                self.windows.append(hwnd)
                if not user.SetWindowDisplayAffinity(hwnd, 0x11):
                    raise OSError()
                draw_rgba(hwnd, Image.new("RGBA", (width,height), color), x, y)
                # Keep the tint on Windows configurations without backdrop blur.
                accent = getattr(user, "SetWindowCompositionAttribute", None)
                if accent:
                    policy = (w.DWORD * 4)(3,0,0,0)
                    data = _Composition(19,c.addressof(policy),c.sizeof(policy))
                    accent(hwnd,c.byref(data))
                if not user.SetWindowPos(hwnd, behind, x, y, width, height, 0x50):
                    raise OSError()
        except (MemoryError, OSError, RuntimeError, ValueError):
            self.hide()


def grab_region(area):
    """Read only the rectangle, not a full virtual desktop followed by a crop."""
    x, y, right, bottom = area
    width, height = right-x, bottom-y
    if width < 1 or height < 1:
        raise ValueError("选区为空")
    desktop = w.HDC(user.GetDC(None))
    dc = bmp = old = None
    try:
        dc = w.HDC(gdi.CreateCompatibleDC(desktop)) if desktop else None
        if dc:
            header = (c.c_uint32 * 10)(40, width, -height, 1 | (32 << 16))
            pixels = c.c_void_p()
            bmp = w.HBITMAP(gdi.CreateDIBSection(dc, header, 0, c.byref(pixels), None, 0))
            if bmp and pixels:
                old = w.HANDLE(gdi.SelectObject(dc, bmp))
                # SRCCOPY, without CAPTUREBLT. Keep layered annotations out.
                if old and gdi.BitBlt(dc, 0, 0, width, height, desktop, x, y, 0x00CC0020):
                    gdi.GdiFlush()
                    buffer = c.string_at(pixels, width * height * 4)
                    return Image.frombytes("RGB", (width, height), buffer, "raw", "BGRX")
    finally:
        if old:
            gdi.SelectObject(dc, old)
        if bmp:
            gdi.DeleteObject(bmp)
        if dc:
            gdi.DeleteDC(dc)
        if desktop:
            user.ReleaseDC(None, desktop)
    return ImageGrab.grab(bbox=area, all_screens=True, include_layered_windows=False)


class RegionChanged(RuntimeError):
    """The user has moved on since selecting the code."""


def draw_rgba(hwnd, image, left, top):
    # Windows uses premultiplied BGRA for ULW_ALPHA.
    width, height = image.size
    header = (c.c_uint32 * 10)(40, width, -height, 1 | (32 << 16))
    data = c.c_void_p()
    dc = w.HDC(gdi.CreateCompatibleDC(None))
    bmp = w.HBITMAP(gdi.CreateDIBSection(dc, header, 0, c.byref(data), None, 0))
    if not bmp or not dc:
        if dc:
            gdi.DeleteDC(dc)
        raise RuntimeError("无法创建透明图层。")
    old = w.HANDLE(gdi.SelectObject(dc, bmp))
    try:
        rgba = image.convert("RGBa")
        b, g, r, a = rgba.split()
        raw = Image.merge("RGBA", (r, g, b, a)).tobytes()
        c.memmove(data, raw, len(raw))
        blend = (c.c_ubyte * 4)(0, 0, 255, 1)
        if not user.UpdateLayeredWindow(hwnd, None, c.byref(w.POINT(left, top)),
                                        c.byref(w.SIZE(width, height)), dc,
                                        c.byref(w.POINT()), 0, blend, 2):
            raise RuntimeError("无法显示透明图层。")
    finally:
        gdi.SelectObject(dc, old)
        gdi.DeleteObject(bmp)
        gdi.DeleteDC(dc)


def changed(before, after):
    """Allow a blinking caret, but dismiss annotations if text moves."""
    diff = ImageChops.difference(before, after)
    return sum(diff.histogram()[32:]) > 70


def moved(before, after, boxes):
    """Look at recognized glyphs, not the entire editor or adjacent panes."""
    diff = ImageChops.difference(before, after)
    for left, top, right, bottom in boxes.values():
        pixels = (right-left)*(bottom-top)
        # A narrow caret or one antialiased edge is not a scroll.
        if sum(diff.crop((left, top, right, bottom)).histogram()[40:]) > max(60, pixels * .045):
            return True
    return False


def render(background, boxes, comments, prefix, opacity):
    """Draw only on the empty part of a line, leaving original glyphs untouched."""
    layer = Image.new("RGBA", background.size)
    draw = ImageDraw.Draw(layer)
    gray = background.convert("L")
    if not boxes:
        return layer, 0
    heights = [b-y for _, y, _, b in boxes.values()]
    mids = sorted((y+b)//2 for _, y, _, b in boxes.values())
    pitch = median([b-a for a, b in zip(mids, mids[1:]) if b-a > 6] or [24])
    size = max(11, min(20, round(min(pitch*.74, median(heights)*1.04))))
    font = ImageFont.truetype("msyh.ttc", size)
    last = -100
    count = 0
    for n in sorted(comments):
        if n not in boxes:
            continue
        _, top, right, bottom = boxes[n]
        y = (top+bottom)//2
        if y-last < size or right+size*5 > background.width:
            continue
        # Test for existing characters, a split pane, or an editor minimap.
        x = right + max(9, size)
        band = gray.crop((x, max(0, y-size//2), min(x+560, gray.width), min(gray.height,y+size//2+1)))
        base = median(band.getpixel((i, j)) for i in range(5) for j in range(band.height))
        low, high = base-27, base+27
        limit = band.width-5
        for j in range(band.width):
            if any(not low <= band.getpixel((j, k)) <= high for k in range(band.height)):
                limit = j-5
                break
        if limit < size*5:
            continue
        color = (135, 208, 174) if base < 135 else (26, 112, 84)
        text = prefix + comments[n]
        if font.getlength(text) > limit:
            lo, hi = 0, len(text)
            while lo < hi:
                mid = (lo + hi + 1)//2
                if font.getlength(text[:mid]+"…") <= limit:
                    lo = mid
                else:
                    hi = mid-1
            text = text[:lo]+"…"
        draw.text((x, y), text, fill=(*color, round(opacity*255)), font=font, anchor="lm")
        last = y
        count += 1
    return layer, count


class Inline:
    def __init__(self, root):
        self.root = root
        self.focus = Focus()
        self.window = None
        self.timer = None
        self.on_change = None

    def hide(self):
        self.focus.hide()
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.window is not None:
            user.DestroyWindow(self.window)
            self.window = None
        self.original = None
        self.footprint = None

    def show(self, area, snapshot, boxes, comments, prefix, opacity, pending=False):
        self.hide()
        self.area, self.tint = area, frost_color(snapshot)
        x, y, right, bottom = area
        screen_right = user.GetSystemMetrics(76) + user.GetSystemMetrics(78)
        self.region = (x, y, min(screen_right, right+540), bottom)
        view = grab_region(self.region)
        self.original = view.convert("L")
        if moved(snapshot, self.original.crop((0, 0, right-x, bottom-y)), boxes):
            raise RegionChanged("原代码位置或内容已变化，请重新框选。")
        self.boxes = boxes
        self.misses = 0
        image, count = render(view, boxes, comments, prefix, opacity)
        self.footprint = image.getchannel("A").point(lambda a: 255 if a else 0)
        if not count and not pending:
            raise RuntimeError("行尾空间不足，请缩短选段或留出右侧空白。")
        # WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW
        hwnd = w.HWND(user.CreateWindowExW(0x080800A0, "STATIC", None, 0x80000000,
                                          x, y, image.width, image.height, None, None, None, None))
        if not hwnd:
            raise RuntimeError("无法创建行尾注释。")
        self.window = hwnd
        if not user.SetWindowDisplayAffinity(hwnd, 0x11):
            raise RuntimeError("系统无法排除透明图层，请在解读窗口中查看。")
        draw_rgba(hwnd, image, x, y)
        user.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
        if not user.SetWindowPos(hwnd, w.HWND(-1), x, y, image.width, image.height, 0x50):
            raise RuntimeError("无法定位行尾注释。")
        if count:
            self.focus.show(self.area, self.tint, self.window)
        self.timer = self.root.after(220, self.check)
        return count

    def refresh(self, boxes, comments, prefix, opacity):
        if not self.window:
            return 0
        image, count = render(self.original, boxes, comments, prefix, opacity)
        if count:
            draw_rgba(self.window, image, *self.region[:2])
            self.footprint = image.getchannel("A").point(lambda a: 255 if a else 0)
            self.focus.show(self.area, self.tint, self.window)
        return count

    def check(self):
        self.timer = None
        try:
            current = grab_region(self.region).convert("L")
            # Only a sustained change under the code or drawn hints detaches
            # them. A blinking caret, minimap or animated sidebar is harmless.
            obstruction = ImageChops.difference(self.original, current)
            displaced = (moved(self.original, current, self.boxes)
                         or sum(obstruction.histogram(self.footprint)[40:]) > 70)
            self.misses = self.misses + 1 if displaced else 0
            if self.misses < 2:
                self.timer = self.root.after(220, self.check)
                return
        except OSError:
            pass
        self.hide()
        if self.on_change:
            self.on_change()
