"""Wrap mixed CJK and Latin text in capture pixels without splitting short terms."""

import re
from collections.abc import Iterator

from PIL.ImageFont import FreeTypeFont

_OPEN = "（【《〈「『［〔“‘([{"
_CLOSE = "，。；：、！？）】》〉」』］〕”’…,.!?;:)]}％%"
# Explicit Latin ranges allow breaks beside CJK without requiring spaces.
_TERM = re.compile(
    r"(?:[+−-](?=\d))?[A-Za-z0-9_]+"
    r"(?:(?:[./:‑–-]|(?<=\d),(?=\d)|(?<=\d)[ \t]*[/⁄][ \t]*(?=\d))[A-Za-z0-9_]+)*"
    r"(?:(?<=\d)[ \t\u00a0\u202f]*(?:[%％‰]|°[CF]|℃|毫秒|微秒|纳秒|千赫兹|兆赫兹|赫兹|字节|"
    r"(?i:[kmgt]i?B(?:/s)?|[kmgtnµμ]?(?:Hz|bps|bit|V|A|W|m|s|F|Ω|g|Wh)|fps|rpm|px|dB)"
    r"(?![A-Za-z0-9_])))?"
)


def _boundaries(part: str) -> bytearray:
    """Mark interior cuts in terms (2) and between capitalized name parts (1)."""
    flags = bytearray(len(part) + 1)
    previous = 0
    for match in _TERM.finditer(part):
        first, last = match.span()
        if last - first > 1:
            flags[first + 1 : last] = b"\x02" * (last - first - 1)
        if part[first].isupper():
            if previous and part[previous:first].isspace():
                flags[previous : first + 1] = b"\x01" * (first - previous + 1)
            previous = last
        else:
            previous = 0
    return flags


def _cut(part: str, flags: bytearray, start: int, end: int) -> int:
    """Prefer whole names, then whole words. Split only if a word cannot fit."""
    word = fallback = 0
    for pos in range(end, start, -1):
        if flags[pos] == 2:
            continue
        fallback = fallback or pos
        if part[pos] in _CLOSE or part[pos - 1] in _OPEN:
            continue
        if not flags[pos]:
            return pos
        word = word or pos
    return word or fallback or end


def wrap(
    text: str, font: FreeTypeFont, width: int, *, breaks: dict[str, bytearray] | None = None
) -> Iterator[str]:
    """Fit each explicit line independently, always advancing at least one glyph."""
    widths: dict[str, float] = {}
    # Reuse break positions during a font search, never across captures.
    if breaks is None:
        breaks = {}
    for part in text.splitlines():
        if part not in breaks:
            breaks[part] = _boundaries(part)
        flags = breaks[part]
        start = 0
        while start < len(part):
            used = 0.0
            end = start
            while end < len(part):
                ch = part[end]
                if ch not in widths:
                    # YaHei Han characters are full-em. Measure other glyphs once per fit.
                    widths[ch] = font.size if "\u4e00" <= ch <= "\u9fff" else font.getlength(ch)
                used += widths[ch]
                if used > width and end > start:
                    break
                end += 1
            if end < len(part):
                end = _cut(part, flags, start, end)
            line = part[start:end].strip()
            if line:
                yield line
            start = end
            while start < len(part) and part[start].isspace():
                start += 1
