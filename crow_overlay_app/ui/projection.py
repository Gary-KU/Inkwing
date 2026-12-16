"""Local translation layers. All coordinates are relative to the captured area."""
from functools import lru_cache
from statistics import median
import winreg

from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps, ImageChops

REPLACE = "原位替换"
DUAL = "双语对照"
CARD = "悬浮卡片"
MODES = (REPLACE, DUAL, CARD)
KEY = "#ff00fe"
_PATH = r"Software\CrowOverlay"


def preferred():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PATH) as key:
            name = winreg.QueryValueEx(key, "DisplayMode")[0]
            if name in MODES:
                return name
    except OSError:
        pass
    return REPLACE


def save(name):
    if name not in MODES:
        raise ValueError(name)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _PATH, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "DisplayMode", 0, winreg.REG_SZ, name)


def capture_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PATH) as key:
            return winreg.QueryValueEx(key, "IncludeTranslationInCapture")[0] == 1
    except OSError:
        return False


def save_capture(enabled):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _PATH, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "IncludeTranslationInCapture", 0, winreg.REG_DWORD, int(enabled))


@lru_cache(48)
def face(size):
    return ImageFont.truetype("msyh.ttc", size)


def colors(im, rect):
    a,b,c,e = rect
    sample = im.crop((a,b,c,e)).convert("RGB")
    # The median of the outer edge excludes most foreground glyphs.
    w,h = sample.size
    edge = [sample.getpixel((x,y)) for y in (0,h-1) for x in range(0,w,max(1,w//128))]
    edge.extend(sample.getpixel((x,y)) for x in (0,w-1) for y in range(0,h,max(1,h//64)))
    bg = tuple(round(median(channel)) for channel in zip(*edge))
    light = sum(v*w for v,w in zip(bg,(.299,.587,.114))) >= 146
    return bg, ("#19202c" if light else "#f4f7ff"), ("#1454a1" if light else "#9cdaca")


def _wrap(text, f, width):
    for part in text.splitlines():
        while part:
            lo,hi = 0,min(len(part),width//2+1)
            while lo<hi:
                k = (lo+hi+1)//2
                if f.getlength(part[:k])<=width:lo=k
                else:hi=k-1
            lo = max(1,lo)
            if lo>1 and lo<len(part) and part[lo] in "，。；：、！？）】”":
                lo-=1
            elif lo<len(part) and part[lo].isascii() and part[lo].isalnum():
                space = part.rfind(" ",0,lo+1)
                if space>lo//2:lo=space
            yield part[:lo].rstrip()
            part = part[lo:].lstrip()


def fit(text,width,height,maximum):
    # Use the actual ink bounds so descenders and Chinese punctuation fit.
    if len(text)>2000 or width<9 or height<8:
        return None
    for size in range(maximum,9,-1):
        f = face(size)
        lines = []
        for line in _wrap(text, f, width):
            lines.append(line)
            if len(lines)>height//max(1,size-3)+1:break
        else:
            if not lines:continue
            boxes = [f.getbbox(s) for s in lines]
            high = sum(box[3]-box[1] for box in boxes)+3*(len(lines)-1)
            if high<=height and all(box[2]-box[0]<=width for box in boxes):
                return f,lines,boxes,high
    return None


def paint(draw,x,y,layout,ink):
    f,lines,boxes,_=layout
    for line,box in zip(lines,boxes):
        draw.text((x-box[0],y-box[1]),line,font=f,fill=ink)
        y+=box[3]-box[1]+3


def text_bounds(im, lines):
    """Use OCR coordinates for alignment even if the selection has wide margins."""
    bounds = [rect for rect, _ in lines]
    if bounds:
        left = max(0, min(r[0] for r in bounds))
        top = max(0, min(r[1] for r in bounds))
        right = min(im.width, max(r[2] for r in bounds))
        bottom = min(im.height, max(r[3] for r in bounds))
        if left < right and top < bottom:
            return left, top, right, bottom
    return 0, 0, im.width, im.height


def _glass(thumb, dark, w, h):
    tint,edge = ("#1e222a","#444c57") if dark else ("#fbfcfd","#cbd4dc")
    blur = ImageOps.fit(thumb,(w,h)).filter(ImageFilter.GaussianBlur(12))
    glass = Image.blend(blur,Image.new("RGB",(w,h),tint),.88)
    mask = Image.new("L",(w,h))
    ImageDraw.Draw(mask).rounded_rectangle((0,0,w-1,h-1),13,fill=255)
    result = Image.new("RGB",(w,h),KEY)
    result.paste(glass,mask=mask)
    ImageDraw.Draw(result).rounded_rectangle((0,0,w-1,h-1),13,outline=edge)
    return result


@lru_cache(12)
def progress_panel(dark, frame=0):
    """A small, fixed-size indicator. Animation never needs a fresh capture."""
    ink,bright,dim,bg,line = (
        ("#e8eef4","#8eebcf","#476d66","#20242b","#48505b") if dark else
        ("#273541","#08775e","#abd9cb","#f9fbfc","#cbd4dc"))
    w,h = 112,34
    panel = Image.new("RGB",(w,h),KEY)
    d = ImageDraw.Draw(panel)
    d.rounded_rectangle((0,0,w-1,h-1),16,fill=bg,outline=line)
    label = "正在翻译"
    font = face(14)
    l,t,r,b = font.getbbox(label)
    d.text((42-l,(h-b-t)//2),label,font=font,fill=ink)
    for i,x in enumerate((15,23,31)):
        active = i==frame
        y = 15 if active else 17
        d.ellipse((x-2,y-2,x+2,y+2),fill=bright if active else dim)
    return panel


def _translation_panel(thumb, dark, text, width, room):
    """Show up to six readable lines and point to the full, scrollable card."""
    f = face(16)
    step = 23
    capacity = min(6,room//step)
    lines = []
    for line in _wrap(text, f, width-34):
        lines.append(line)
        if len(lines)>capacity:
            break
    if not lines or capacity<1:
        return None
    more = len(lines)>capacity
    hint = "切到「卡片」查看全文"
    if more and (capacity<2 or width<face(12).getlength(hint)+34):
        return None
    lines = lines[:capacity-1] if more else lines
    ink,accent = ("#f1f5fb","#89e6c8") if dark else ("#17212b","#08775e")
    boxes = [f.getbbox(s) for s in lines]
    span = max(r-l for l,_,r,_ in boxes)
    if more:
        span = max(span, round(face(12).getlength(hint)))
    w = min(width, max(64,span+34))
    h = 38+(len(lines)-1)*step+(step if more else 0)
    panel = _glass(thumb,dark,w,h)
    d = ImageDraw.Draw(panel)
    d.rounded_rectangle((10,12,12,25),1,fill=accent)
    for i,(s,box) in enumerate(zip(lines,boxes)):
        d.text((20-box[0],19+i*step),s,font=f,fill=ink,anchor="lm")
    if more:
        d.text((20,h-18),hint,font=face(12),fill=accent,anchor="lm")
    return panel,dark


def focus_panel(im, source, translation, available, *, separate=False, waiting=False):
    """Frost only the selected pixels. Never capture the surrounding desktop."""
    limit, height = available
    width = min(limit-16, 920, max(360, im.width+40))
    room = min(height-72, 720)-36
    if width < 120 or room < 40:
        return None
    thumb = im.convert("RGB")
    thumb.thumbnail((96, 96))
    dark = median(thumb.convert("L").tobytes()) < 112
    if separate:
        if waiting:
            return progress_panel(dark),dark
        width = min(limit-16, 540, max(256, im.width))
        return _translation_panel(thumb,dark,translation,width,room)

    # If there's no space outside the selection, retain the combined fallback.
    for size in (20, 18, 16, 14):
        first = fit(source, width-40, room//2, size-3)
        if not first:
            continue
        second = fit(translation, width-40, room-first[-1], size)
        if second:
            break
    else:
        return None
    w = min(width, max(190, im.width+40, max(r-l for row in (first,second) for l,_,r,_ in row[2])+40))
    content = first[-1]+second[-1]+10
    h = max(content+26, min(room+36, im.height+16, content+70))
    top = (h-content)//2
    muted,ink,mark = (("#bcc1ca","#ffffff","#60e4b0") if dark else
                      ("#535e6a","#111820","#008565"))
    result = _glass(thumb,dark,w,h)
    d = ImageDraw.Draw(result)
    d.rounded_rectangle((2,6,6,h-7),2,fill=mark)
    paint(d,20,top,first,muted)
    paint(d,20,top+first[-1]+10,second,ink)
    return result,dark


def _distance(a, b):
    # Luminance alone misses e.g. a thin red icon on a neutral button.
    r, g, b = ImageChops.difference(a, b).split()
    return ImageChops.lighter(r, ImageChops.lighter(g, b))


def _surface(src):
    """Interpolate the clean top and bottom borders, including diagonal gradients."""
    w, h = src.size
    top = src.crop((0, 0, w, 1))
    bottom = src.crop((0, h-1, w, h))
    # A busy edge can be a neighbouring widget, a divider or a photograph.
    # Do not propagate it across the old text.
    edges = (top, bottom, src.crop((0, 0, 1, h)), src.crop((w-1, 0, w, h)))
    for edge in edges:
        n = max(edge.size)
        if n > 1:
            row = edge if edge.height == 1 else edge.transpose(Image.Transpose.TRANSPOSE)
            if _distance(row.crop((0, 0, n-1, 1)), row.crop((1, 0, n, 1))).getextrema()[1] > 12:
                return None
    ramp = Image.new("L", (1, h))
    ramp.putdata([round(255*i/(h-1)) for i in range(h)])
    return Image.composite(bottom.resize(src.size), top.resize(src.size), ramp.resize(src.size))


def _source_ink(src, delta, bg, fallback):
    """Prefer solid source strokes to antialiased fringes, retaining their hue."""
    hist = delta.histogram()
    pixels = sum(hist[6:])
    if not pixels:
        return fallback
    limit = max(1, pixels//6)
    count = 0
    for threshold in range(255, 5, -1):
        count += hist[threshold]
        if count >= limit:
            break
    mask = delta.point([0]*threshold + [255]*(256-threshold))
    channels = src.histogram(mask=mask)
    color = []
    for offset in (0, 256, 512):
        left = count//2
        for i, amount in enumerate(channels[offset:offset+256]):
            left -= amount
            if left < 0:
                color.append(i)
                break
    def luminance(rgb):
        return sum(c*k for c,k in zip(rgb, (.299,.587,.114)))
    paper, ink = luminance(bg), luminance(color)
    if abs(paper-ink) < 76:
        target = 0 if paper >= 128 else 255
        ratio = min(1, (76 - (ink-paper if target else paper-ink)) / max(1,abs(target-ink)))
        color = [round(c + (target-c)*ratio) for c in color]
    return tuple(color)


@lru_cache(36)
def _bold_face(size):
    return ImageFont.truetype("msyhbd.ttc", size)


def _replacement_face(delta):
    # Area relative to contour length estimates stroke width without being
    # biased by a line's length or the spaces between words.
    limit = max(8, round(delta.getextrema()[1] * .48))
    mask = delta.point([0]*limit + [255]*(256-limit))
    box = mask.getbbox()
    if not box or box[2]-box[0] < 15:
        return face
    area = mask.histogram()[255]
    contour = sum(ImageChops.difference(mask,ImageChops.offset(mask,x,y)).histogram()[255]
                  for x,y in ((1,0),(0,1)))
    if contour and 2*area/contour > max(1.32,(box[3]-box[1])*.135):
        return _bold_face
    return face


def _replacement(layer, im, rect, text, rects, typical):
    """Change only the old and new glyph pixels, never an opaque line rectangle."""
    a,b,c,e = rect
    width,height = c-a,e-b
    if height < 11 or width < 6 or len(text)>2000:
        return False
    src = im.crop(rect).convert("RGB")
    background = _surface(src)
    if background is None:
        return False
    delta = _distance(src, background)
    hist = delta.histogram()
    # Smooth gradients should match behind letters. If little clean background
    # remains, reject texture rather than painting a strip through the picture.
    if sum(hist[:6]) < width*height*.32 and sum(hist[6:32]) > width*height*.15:
        return False
    bg, fallback, _ = colors(im, rect)
    color = _source_ink(src, delta, bg, fallback)
    font = _replacement_face(delta)
    target = typical if abs(height-typical)<=min(5,typical*.22) else height
    maximum = min(42, max(12, target-3))
    # Only borrow a short, verified run of truly empty pixels. A faint border
    # or an OCR-missed icon must stop expansion even on a similar background.
    right = c
    if font(maximum).getlength(text) > width-3 and c < im.width:
        end = min([im.width, c+min(96,width//2)] +
                  [x-2 for x,y,r,d in rects if x>=c and y<e and d>b])
        if end > c:
            extra = im.crop((c,b,end,e)).convert("RGB")
            edge = src.crop((width-1,0,width,height)).resize(extra.size)
            diff = _distance(extra,edge).point([0]*5+[255]*251)
            obstruction = diff.getbbox()
            right += max(0,obstruction[0]-3) if obstruction else end-c
    # Keep the same baseline for short and tall glyphs and a stable em size
    # across neighbouring lines. Prefer a readable fallback to miniature type.
    for size in range(maximum, max(12,round(maximum*.85))-1, -1):
        f = font(size)
        l,t,r,d = f.getbbox(text)
        if r-l <= right-a-3 and d-t <= height:
            break
    else:
        return False
    _,top,_,bottom = f.getbbox("国")
    y = max(-t,min(height-d,round((height-top-bottom)/2)))
    patch = im.crop((a,b,right,e)).convert("RGB")
    clean = delta.point([0]*4+[255]*252)
    patch.paste(background,(0,0),clean)
    changed = Image.new("L",patch.size)
    changed.paste(clean)
    glyphs = Image.new("L",patch.size)
    ImageDraw.Draw(glyphs).text((2-l,y),text,font=f,fill=255)
    patch.paste(color,(0,0,*patch.size),glyphs)
    changed = ImageChops.lighter(changed,glyphs.point([0]+[255]*255))
    layer.paste(patch,(a,b),changed)
    return True


def _prose_lines(text, font, width):
    # CJK glyphs are full-em in YaHei. Avoid repeated full-string FreeType
    # measurements for each binary search on each line of a long paragraph.
    widths = {}
    for part in text.splitlines():
        start = 0
        while start < len(part):
            used = end = space = 0
            for ch in part[start:]:
                if ch not in widths:
                    widths[ch] = font.size if "\u4e00" <= ch <= "\u9fff" else font.getlength(ch)
                if used + widths[ch] > width and end:
                    break
                used += widths[ch]
                end += 1
                if ch.isspace():
                    space = end
            until = start+end
            if until < len(part) and end>1:
                if part[until] in "，。；：、！？）】”":
                    until -= 1
                elif space>end//2 and part[until].isascii() and part[until].isalnum():
                    until = start+space
            line = part[start:until].strip()
            if line:
                yield line
            start = until


def _layout_prose(text, width, height, typical):
    """Choose a legible size, then paginate instead of shrinking indefinitely."""
    # Keep Chinese prose close to the original x-height, with room for strokes.
    minimum = min(12,max(9,min(height,width)-1))
    maximum = max(minimum,min(20,round(typical*1.35),height-1,width-1))
    for size in range(maximum,minimum-1,-1):
        font = face(size)
        step = size + max(2,round(size*.19))
        lines = list(_prose_lines(text,font,width))
        rows = max(1,(height+step-size)//step)
        if len(lines) <= rows:
            break
    return font, step, rows, lines


def _write_page(image, spec, page):
    (x,y,r,b),ink,f,step,n,lines = spec
    start = min(page,(len(lines)-1)//n)*n
    d = ImageDraw.Draw(image)
    visible = lines[start:start+n]
    margin = min(3,max(0,(b-y-f.size-(len(visible)-1)*step)//2))
    for i,s in enumerate(visible):
        l,t,right,bottom = f.getbbox(s)
        top = y + margin + i*step
        baseline = min(b-bottom,max(y-t,top+(f.size-t-bottom)//2))
        d.text((x-l,baseline),s,font=f,fill=ink)


class InlinePages:
    """Retain one full-size overlay, even when the selection spans many pages."""
    def __init__(self, im, blocks, source):
        w,h = im.size
        self.image = Image.new("RGB",im.size,KEY)
        self.overflow = []
        self.count = 1
        self.index = 0
        typical = max(1,median(b-y for (x,y,r,b),s in source))
        rects = [(max(0,x-2), max(0,y-2), min(w,r+2), min(h,b+2))
                 for (x,y,r,b),_ in blocks]
        originals = {rect for rect,_ in source}
        for rect,(box,text) in zip(rects,blocks):
            if not text.strip():
                continue
            x,y,r,b = rect
            if x>=r or y>=b:
                continue
            if box in originals and _replacement(self.image,im,rect,text,rects,typical+4):
                continue
            # A paragraph's external border is much cleaner than the 1–2 px
            # gaps between typeset lines. Rebuild only this block, not its neighbours.
            if len(blocks)==1 and (r-x<16 or b-y<11):
                x,y,r,b = rect = (0,0,w,h)
            sample = im.crop(rect).convert("RGB")
            bg,ink,_ = colors(im,rect)
            clean = _surface(sample) if sample.height>1 else None
            if clean is None:
                clean = Image.new("RGB",sample.size,bg)
            inset = 2 if r-x>=28 else 0
            f,step,rows,lines = _layout_prose(text,r-x-2*inset,b-y,typical)
            if not lines:
                continue
            spec = ((x+inset,y,r-inset,b),ink,f,step,rows,lines)
            self.image.paste(clean,(x,y))
            _write_page(self.image,spec,0)
            if len(lines)>rows:
                self.overflow.append((rect,clean,spec))
                self.count = max(self.count,(len(lines)+rows-1)//rows)

    def turn(self, delta):
        index = min(self.count-1,max(0,self.index+delta))
        if index == self.index:
            return False
        self.index = index
        for (x,y,r,b),clean,spec in self.overflow:
            self.image.paste(clean,(x,y))
            _write_page(self.image,spec,index)
        return True


PAGER_WIDTH = 102


def with_pager(toolbar_image, pages, dark):
    """The additional controls occupy their own hit area left of the mode switch."""
    bg,line,ink,off = (("#20242b","#48505b","#a1f3d8","#727c88") if dark else
                       ("#fafbfd","#cbd4dc","#08664e","#91a0ad"))
    result = Image.new("RGBA",(PAGER_WIDTH+WIDTH,HEIGHT))
    result.paste(toolbar_image,(PAGER_WIDTH,0))
    d = ImageDraw.Draw(result)
    d.rounded_rectangle((0,0,PAGER_WIDTH-7,HEIGHT-1),15,fill=bg,outline=line)
    d.text((48,19),f"{pages.index+1}/{pages.count}",anchor="mm",font=face(12),fill=ink)
    for x,dx,on in ((15,-1,pages.index>0),(81,1,pages.index+1<pages.count)):
        d.line([(x-2*dx,15),(x+2*dx,20),(x-2*dx,25)],width=2,fill=ink if on else off)
    return result


def render(im,blocks,source=None):
    """Use logical paragraphs when OCR coordinates are available."""
    if source and blocks:
        # Dual mode composes its own panel on demand. Avoid drawing two
        # unused alternatives, including the old strip's repeated font fits.
        pages = InlinePages(im,blocks,source)
        return pages.image, None, None, pages
    w,h=im.size
    replace=Image.new("RGB",(w,h),KEY)
    dual=Image.new("RGB",(w,h),KEY)
    dd=ImageDraw.Draw(dual)
    rects=[(max(0,a-2),max(0,b-2),min(w,c+2),min(h,e+2)) for (a,b,c,e),_ in blocks]
    good=parallel=bool(blocks)
    occupied=rects.copy()
    typical=round(median(e-b for a,b,c,e in rects)) if rects else 0
    for (a,b,c,e),(_,text) in zip(rects,blocks):
        if a>=c or b>=e or not text.strip():
            return None,None,None
        height=typical if abs(e-b-typical)<=5 else e-b
        if good and not _replacement(replace,im,(a,b,c,e),text,rects,typical):
            good=False
        # Use the line gap only when the pixels there are genuinely empty.
        layout=fit(text,min(w-a-4,max(c-a,160)),22,min(18,max(12,height-3)))
        if not layout:
            parallel=False
            continue
        end=a+max(r-l for l,_,r,_ in layout[2])+4
        top=b-layout[-1]-5
        if top<0 or any(x<end and right>a and bot>top and y<b for x,y,right,bot in occupied):
            parallel=False
            continue
        band=(a,top,end,b)
        low,high=im.crop(band).convert("L").getextrema()
        if high-low>34:
            parallel=False
            continue
        bg,_,accent=colors(im,band)
        dd.rectangle((a,top,end-1,b-1),fill=bg)
        paint(dd,a+2,top+1,layout,accent)
        occupied.append(band)

    # Dense paragraphs get one aligned strip outside the original selection.
    strip=None
    if blocks and (not parallel or not good):
        text="\n".join(t for _,t in blocks)
        width=min(840,max(242,w))
        layout=fit(text,width-26,208,17)
        if layout:
            width=max(50,min(width,max(r-l for l,_,r,_ in layout[2])+26))
            strip=Image.new("RGB",(width,layout[-1]+20),KEY)
            d=ImageDraw.Draw(strip)
            bg,ink,accent=colors(im,rects[0])
            d.rounded_rectangle((0,0,width-1,strip.height-1),10,fill=bg,outline=accent)
            paint(d,13,10,layout,ink)
    return replace if good else None,dual if parallel else None,strip

WIDTH, HEIGHT = 336, 40
TOOLS = ((REPLACE,55),(DUAL,105),(CARD,157),("retry",195),("copy",229),
         ("capture",263),("menu",297),("close",WIDTH))


def tool_label(tool, live, paused, capture, copied, waiting):
    if tool == "retry":
        if live:
            return "继续实时翻译" if paused else "暂停实时翻译"
        return "正在翻译…" if waiting else "重新翻译"
    return {
        REPLACE: REPLACE, DUAL: DUAL, CARD: CARD,
        "copy": "已复制译文" if copied else "复制译文",
        "capture": "截图保留译文 · 已开启" if capture else "截图保留译文 · 已关闭",
        "menu": "更多选项", "close": "结束本次翻译  Esc",
    }.get(tool, "")


@lru_cache(36)
def tooltip(label, dark):
    ink,bg,line = ("#f2f6fb","#272c34","#4c555f") if dark else ("#202b36","#fbfcfe","#cdd5de")
    font = face(13)
    l,t,r,b = font.getbbox(label)
    w,h = r-l+22,28
    result = Image.new("RGB",(w,h),KEY)
    d = ImageDraw.Draw(result)
    d.rounded_rectangle((0,0,w-1,h-1),10,fill=bg,outline=line)
    d.text((11-l,(h-b-t)//2),label,font=font,fill=ink)
    return result


@lru_cache(48)
def toolbar(theme, mode, hover, live, paused, waiting=False, focus_dark=None, capture=False, copied=False, frame=None):
    from crow_overlay_app.ui.theme import THEMES
    dark = theme == THEMES[1] if focus_dark is None else focus_dark
    if dark:
        top,bottom,line,track,ink,muted = "#292e36","#1b1e25","#484f58","#15191f","#e4e9f0","#78828d"
        active,on,mark,over,tint = "#8eebcf","#0b382e","#80ebc8","#383f49","#25463f"
    else:
        top,bottom,line,track,ink,muted = "#ffffff","#f4f7fa","#c6cfd8","#e9eef3","#344251","#9ca8b6"
        active,on,mark,over,tint = "#08775e","#ffffff","#006c51","#dce4eb","#d7f1e8"
    w,h = WIDTH*3,HEIGHT*3
    gradient = ImageOps.colorize(Image.linear_gradient("L"), top, bottom)
    img = gradient.resize((w,h))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((1,1,w-2,h-2),47,outline=line,width=3)
    d.rounded_rectangle((12,12,466,107),36,fill=track)
    d.line((481,37,481,82),line,width=3)
    d.line((893,37,893,82),line,width=3)
    start = 0
    for tool,end in TOOLS:
        if tool in MODES:
            x = 15+150*MODES.index(tool)
            selected = mode==tool
            if selected or hover==tool:
                d.rounded_rectangle((x+2,18,x+147,101),31,fill=active if selected else over)
            label = {REPLACE:"原位", DUAL:"双语", CARD:"卡片"}[tool]
            f = ImageFont.truetype("msyhbd.ttc",40) if selected else face(40)
            l,t,r,b = f.getbbox(label)
            d.text((x+75-(l+r)//2,59-(t+b)//2),label,font=f,fill=on if selected else ink)
            start = end
            continue
        cx = (start+end)*3//2
        if tool=="retry":cx+=6
        if tool=="close":cx-=3
        start=end
        disabled = (waiting and tool=="retry" and not live) or (waiting and tool=="copy")
        selected = (tool=="capture" and capture) or (tool=="copy" and copied)
        color = muted if disabled else mark if selected else ink
        if (hover==tool and not disabled) or selected:
            fill = tint if selected else over
            if hover==tool=="close":
                color,fill = ("#ffb1b5","#593238") if dark else ("#b12236","#ffe2e4")
            d.rounded_rectangle((cx-42,18,cx+42,101),29,fill=fill)
        def point(a,b):
            return cx+round(a*3),60+round(b*3)
        def stroke(*points):
            pts = [point(*xy) for xy in points]
            d.line(pts,fill=color,width=4,joint="curve")
            for a,b in (pts[0],pts[-1]):
                d.ellipse((a-2,b-2,a+2,b+2),fill=color)
        if tool=="retry":
            if frame is not None and waiting and not live:
                d.ellipse((point(-6.5,-6.5),point(6.5,6.5)),outline=muted,width=3)
                d.arc((point(-6.5,-6.5),point(6.5,6.5)),frame*45,frame*45+110,fill=mark,width=5)
            elif live and paused:
                d.polygon([point(-4,-6),point(6,0),point(-4,6)],fill=color)
            elif live:
                for a in (-3,3):
                    d.rounded_rectangle((point(a-1.3,-6),point(a+1.3,6)),4,fill=color)
            else:
                d.arc((point(-6.5,-6.5),point(6.5,6.5)),15,325,fill=color,width=4)
                stroke((5.5,-7.5),(5.5,-3),(1,-3))
        elif tool=="copy":
            if copied:
                stroke((-6,0),(-1.8,4.2),(6,-4))
            else:
                d.rounded_rectangle((point(-3,-3),point(6.5,7)),7,outline=color,width=4)
                d.arc((point(-7,-7),point(-2,-2)),180,270,fill=color,width=4)
                stroke((-6.4,3),(-6.4,-4.5))
                stroke((-4.5,-6.4),(2,-6.4))
        elif tool=="capture":
            stroke((-5,-4),(-3.5,-4),(-2,-6.5),(2,-6.5),(3.5,-4),(5,-4))
            d.rounded_rectangle((point(-7.5,-4.7),point(7.5,6)),7,outline=color,width=4)
            d.ellipse((point(-3,-2.3),point(3,3.7)),outline=color,width=4)
        elif tool=="menu":
            for a in (-5,0,5):
                d.ellipse((point(a-1.2,-1.2),point(a+1.2,1.2)),fill=color)
        elif tool=="close":
            stroke((-5,-5),(5,5))
            stroke((-5,5),(5,-5))
    img=img.resize((WIDTH,HEIGHT),Image.Resampling.LANCZOS)
    mask=Image.new("L",img.size)
    ImageDraw.Draw(mask).rounded_rectangle((0,0,WIDTH-1,HEIGHT-1),16,fill=255)
    img.putalpha(mask)
    return img
