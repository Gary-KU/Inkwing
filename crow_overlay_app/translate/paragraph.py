"""Keep wrapped prose in its column. All rectangles are selection-relative."""

import re
from collections.abc import Callable, Sequence
from statistics import median

from crow_overlay_app.platform.win32 import Rect

Line = tuple[Rect, str]


def _time_fields(text: str) -> bool:
    """Keep bar-separated schedule and log fields out of adjacent prose."""
    return ("|" in text or "·" in text) and re.search(r"\b\d{1,2}:\d{2}\b", text) is not None


def bounds(lines: Sequence[Line]) -> Rect:
    return (
        min(box[0] for box, _ in lines),
        min(box[1] for box, _ in lines),
        max(box[2] for box, _ in lines),
        max(box[3] for box, _ in lines),
    )


def _continues(previous: Line, current: Line, line_height: float) -> bool:
    (left, top, right, bottom), text = previous
    (next_left, next_top, next_right, next_bottom), following = current
    # Avoid joining across columns, large paragraph gaps, controls and lists.
    dy = (next_top + next_bottom - top - bottom) / 2
    if not (0.35 * line_height <= dy <= 1.95 * line_height):
        return False
    if min(right, next_right) - max(left, next_left) < 0.68 * min(
        right - left, next_right - next_left
    ) or right - left < 0.69 * (next_right - next_left):
        return False
    if (
        abs(left - next_left) > max(2 * line_height, 0.09 * (right - left))
        or right - left < 6 * line_height
    ):
        return False
    if re.match(r"^(?:[-•●▪*]\s|\d+[.)]\s|\[|//|#|(?:INFO|WARN|ERROR|DEBUG)\b)", following):
        return False
    if _time_fields(following) or _time_fields(text):
        return False
    if re.search(r"(?:[{};]|https?://|[\\/][\w.-]+/|^\s*\[)", text):
        return False
    if text.endswith((".", "!", "?", "。", "？", "！")) and next_left - left > line_height:
        return False
    return (
        len(re.findall(r"[A-Za-z]{2,}", text)) >= 4
        or len(re.findall(r"[一-鿿]", text)) >= 9
        or (text.endswith("-") and len(text) >= 20)
    )


def _join(lines: Sequence[Line]) -> str:
    text = lines[0][1].strip()
    for _, fragment in lines[1:]:
        fragment = fragment.strip()
        if text.endswith("-") and fragment[:1].isalpha():
            # Recover typical suffixes split at a typeset line break, without
            # stripping hyphens from compounds such as low-rank.
            if re.match(r"(?:tion|ment|able|ance|ing|ism|ity|ness|ously|iment)\w*\b", fragment):
                text = text[:-1]
            text += fragment
        elif re.search(r"[一-鿿，。！？]$", text) and re.match(r"[一-鿿]", fragment):
            text += fragment
        else:
            text += " " + fragment
    return text


def paragraphs(lines: Sequence[Line]) -> list[Line]:
    """Group visually consecutive prose without crossing columns or code blocks."""
    if not lines:
        return []
    height = max(1, median(bottom - top for (left, top, right, bottom), text in lines))
    units = []
    group = []
    for line in lines:
        if group and not _continues(group[-1], line, height):
            units.append((bounds(group), _join(group)))
            group = []
        group.append(line)
    units.append((bounds(group), _join(group)))
    return units


def translate(
    lines: Sequence[Line], convert: Callable[[str], str], byte_limit: int = 1480
) -> list[Line]:
    """One conversion per provider-sized batch, never retry merely for line breaks."""
    results = []
    pending = []
    used = 0

    def flush():
        value = convert("\n".join(text for _, text in pending)).strip()
        translated = [text.strip() for text in value.splitlines() if text.strip()]
        if len(pending) == len(translated):
            results.extend((box, text) for (box, _), text in zip(pending, translated))
        else:
            # Providers may merge or introduce lines. Reflow the response as
            # one block instead of sending every line back to the network.
            results.append((bounds(pending), value))

    for rect, text in paragraphs(lines):
        length = len(text.encode("utf8"))
        if pending and (used + length > byte_limit or rect[1] < pending[-1][0][1] - 8):
            flush()
            pending = []
            used = 0
        pending.append((rect, text))
        used += length + 1
    if pending:
        flush()
    return results
