"""Local translation layers. All coordinates are relative to the captured area."""
from functools import lru_cache
from statistics import median
import winreg

from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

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


def render(im,blocks):
    """Return a replacement layer and a bilingual layer, or a readable fallback."""
    w,h=im.size
    replace=Image.new("RGB",(w,h),KEY)
    dual=Image.new("RGB",(w,h),KEY)
    dr,dd=ImageDraw.Draw(replace),ImageDraw.Draw(dual)
    rects=[(max(0,a-2),max(0,b-2),min(w,c+2),min(h,e+2)) for (a,b,c,e),_ in blocks]
    good=parallel=bool(blocks)
    occupied=rects.copy()
    typical=round(median(e-b for a,b,c,e in rects)) if rects else 0
    for (a,b,c,e),(_,text) in zip(rects,blocks):
        if a>=c or b>=e or not text.strip():
            return None,None,None
        bg,ink,accent=colors(im,(a,b,c,e))
        height=typical if abs(e-b-typical)<=5 else e-b
        maximum=min(38,max(13,height-2))
        width=c-a
        # A longer translation may borrow blank pixels, never another label.
        if c<w and face(maximum).getlength(text)>width-2:
            end=min([w,c+320]+[xx-2 for xx,yy,rr,bb in occupied if xx>=c and yy<e and bb>b])
            if end>c:
                sample=im.crop((c,b,end,e)).convert("RGB")
                import PIL.ImageChops as chops
                diff=chops.difference(sample,Image.new("RGB",sample.size,bg))
                columns=diff.convert("L").point(lambda n:255 if n>20 else 0).getprojection()[0]
                width+=max(0,next((i for i,v in enumerate(columns) if v),end-c)-2)
        layout=fit(text,width-2,e-b,maximum)
        if not layout:
            good=False
        else:
            right=max(c,a+2+max(r-l for l,_,r,_ in layout[2]))
            dr.rectangle((a,b,right-1,e-1),fill=bg)
            paint(dr,a+1,b+(e-b-layout[-1])//2,layout,ink)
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
    from crow_style import THEMES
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
