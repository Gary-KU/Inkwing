"""Keep wrapped prose in its column. All rectangles are selection-relative."""
import re
from statistics import median


def bounds(lines):
    return (min(r[0] for r,_ in lines), min(r[1] for r,_ in lines),
            max(r[2] for r,_ in lines), max(r[3] for r,_ in lines))


def _continues(previous, current, line_height):
    (x,y,r,b), text = previous
    (a,c,e,d), following = current
    # Avoid joining across columns, large paragraph gaps, controls and lists.
    dy = (c+d-y-b)/2
    if not (.35*line_height <= dy <= 1.95*line_height):
        return False
    if min(r,e)-max(x,a) < .68*min(r-x,e-a) or r-x < .69*(e-a):
        return False
    if abs(x-a) > max(2*line_height, .09*(r-x)) or r-x < 6*line_height:
        return False
    if re.match(r"^(?:[-•●▪*]\s|\d+[.)]\s|\[|//|#|(?:INFO|WARN|ERROR|DEBUG)\b)",following):
        return False
    if re.search(r"(?:[{};]|https?://|[\\/][\w.-]+/|^\s*\[)",text):
        return False
    if text.endswith((".", "!", "?", "。", "？", "！")) and a-x > line_height:
        return False
    return (len(re.findall(r"[A-Za-z]{2,}",text)) >= 4
            or len(re.findall(r"[一-鿿]",text)) >= 9
            or (text.endswith("-") and len(text)>=20))


def _join(lines):
    text = lines[0][1].strip()
    for _,s in lines[1:]:
        s = s.strip()
        if text.endswith("-") and s[:1].isalpha():
            # Recover typical suffixes split at a typeset line break, without
            # stripping hyphens from compounds such as low-rank.
            if re.match(r"(?:tion|ment|able|ance|ing|ism|ity|ness|ously|iment)\w*\b",s):
                text = text[:-1]
            text += s
        elif re.search(r"[一-鿿，。！？]$",text) and re.match(r"[一-鿿]",s):
            text += s
        else:
            text += " "+s
    return text


def paragraphs(lines):
    if not lines:
        return []
    height = max(1,median(b-y for (x,y,r,b),s in lines))
    units = []
    group = []
    for line in lines:
        if group and not _continues(group[-1],line,height):
            units.append((bounds(group),_join(group)))
            group = []
        group.append(line)
    units.append((bounds(group),_join(group)))
    return units


def translate(lines, convert, byte_limit=1480):
    """One conversion per provider-sized batch, never retry merely for line breaks."""
    results = []
    pending = []
    used = 0

    def flush():
        value = convert("\n".join(s for _,s in pending)).strip()
        translated = [s.strip() for s in value.splitlines() if s.strip()]
        if len(pending)==len(translated):
            results.extend((r,s) for (r,_),s in zip(pending,translated))
        else:
            # Providers may merge or introduce lines. Reflow the response as
            # one block instead of sending every line back to the network.
            results.append((bounds(pending),value))

    for rect,text in paragraphs(lines):
        length = len(text.encode("utf8"))
        if pending and (used+length > byte_limit or rect[1] < pending[-1][0][1]-8):
            flush()
            pending = []
            used = 0
        pending.append((rect,text))
        used += length+1
    if pending:
        flush()
    return results
