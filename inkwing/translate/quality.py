"""Keep structured English metadata out of the local model's prose decoder."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

_MONTHS = [
    "jan",
    "feb",
    "mar",
    "apr",
    "may",
    "jun",
    "jul",
    "aug",
    "sep",
    "oct",
    "nov",
    "dec",
]
_WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?"
    r"|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
)
_ORDINAL = r"(?:st|nd|rd|th)?"
_WEEKDAY = r"Mon(?:day)?|Tue(?:sday)?|Wed(?:nesday)?|Thu(?:rsday)?|Fri(?:day)?|Sat(?:urday)?|Sun(?:day)?"
_CLOCK = r"(?:[01]?\d|2[0-3]):[0-5]\d(?:\s?[ap]m)?"
_DATE = re.compile(
    rf"(?P<mark>[📅🗓]\ufe0f?\s*)?(?:(?P<first>{_WEEKDAY})\.?,?\s+)?"
    rf"(?:(?P<day>\d{{1,2}}){_ORDINAL}\s+(?P<month>{_MONTH})"
    rf"|(?P<us_month>{_MONTH})\s+(?P<us_day>\d{{1,2}}){_ORDINAL}),?\s+(?P<year>\d{{4}})"
    rf"(?:\s*\((?P<weekday>{_WEEKDAY})\.?\))?"
    rf"(?P<time>(?:\s*[|·]\s*|\s+){_CLOCK}(?:\s*[-–—]\s*{_CLOCK})?)?"
    r"(?:(?P<sep>\s*[|·]\s*)(?P<venue>.+))?",
    re.IGNORECASE | re.ASCII,
)
# A title byline needs both a capitalized name and an uppercase identifier.
_BYLINE = re.compile(
    r"(?:[\U0001f300-\U0001faff]\ufe0f?\s*)?[A-Z][\w&.-]{1,40}(?: [A-Z][\w&.-]{1,40}){0,3} "
    r"\([A-Z]{2,12}(?:[/&-][\w.-]{1,24})*\)\s+(?=[A-Z])"
)
_EVENT = re.compile(
    r"(?P<colon>:\s*)?\bhands[- ]on (?P<kind>workshop|seminar|course)s?(?P<series> series)?$",
    re.IGNORECASE | re.ASCII,
)
_EVENT_NAMES = {"workshop": "工作坊", "seminar": "研讨会", "course": "课程"}
_BUSINESS = re.compile(
    r"\b(?:AI[- ]native (?:compan(?:y|ies)|business(?:es)?|start-?ups?)|"
    r"AI start-?ups?|entrepreneurs?|founders?|investors?|venture capital|"
    r"fundraising|business strategy|market growth)\b",
    re.IGNORECASE,
)
_NATIVE = re.compile(r"\bAI[- ]native\b", re.IGNORECASE)
# Do not normalize identifiers, paths, commands or software startup instructions.
_EXCLUDE = re.compile(
    r"[{};_=\\/]|(?<!\w)(?:boot|reboot|system|server|process|debug|games?|sports?|football)\b"
    r"|\b(?:on|at|during|before|after)\s+(?:\w+\s+)?start-?up\b",
    re.IGNORECASE,
)
_CANDIDATE = re.compile(
    r"\d{4}|\([A-Z]{2}|hands[- ]on|playbook|start-?up|AI[- ]native|launching and scaling",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class _Line:
    content: str
    prefix: str = ""
    suffix: str = ""
    native: bool = False

    def render(self, value: str) -> str:
        if self.native:
            # Restore the qualifier only against an unambiguous AI reference.
            value = re.sub(r"(?<![A-Za-z])(?:AI|人工智能)(?![A-Za-z]) *", "AI 原生", value)
            value = re.sub(r"(?<=[一-鿿])AI 原生", " AI 原生", value)
        return self.prefix + value + self.suffix


def _schedule(match: re.Match[str]) -> _Line | None:
    m = match.groupdict("")
    day = int(m["day"] or m["us_day"])
    month = _MONTHS.index((m["month"] or m["us_month"])[:3].lower()) + 1
    try:
        dt = date(int(m["year"]), month, day)
    except ValueError:
        return None
    label = f"{m['mark']}{dt.year}年{dt.month}月{dt.day}日"
    if m["first"] and m["weekday"]:
        return None
    if weekday := m["first"] or m["weekday"]:
        # Preserve the supplied weekday, even when the source is inconsistent.
        label += "（周" + "一二三四五六日"[_WEEKDAYS.index(weekday[:3].lower())] + "）"
    return _Line(m["venue"], label + m["time"] + m["sep"])


def _startup(match: re.Match[str]) -> str:
    return "start-up companies" if match[0].lower().endswith("s") else "start-up company"


def _prepare(line: str) -> _Line:
    if (match := _DATE.fullmatch(line)) and (schedule := _schedule(match)):
        return schedule
    prefix = suffix = ""
    if byline := _BYLINE.match(line):
        prefix, line = byline[0], line[byline.end() :]
    if _EXCLUDE.search(line):
        return _Line(prefix + line)
    if (event := _EVENT.search(line)) and (not event.start() or event["colon"]):
        suffix = "：" if event["colon"] else ""
        suffix += "系列实战" if event["series"] else "实战"
        suffix += _EVENT_NAMES[event["kind"].lower()]
        line = line[: event.start()]
    native = False
    if _BUSINESS.search(line):
        # OPUS treats playbook as a game and startup as a boot operation.
        # Disambiguate the English input, letting the model order the sentence.
        native = bool(_NATIVE.search(line)) and not re.search(
            r"\bAI\b|artificial intelligence",
            _NATIVE.sub("", line),
            flags=re.IGNORECASE,
        )
        if native:
            line = _NATIVE.sub("AI", line)
        # Keep business idioms short enough for the small local decoder.
        line = re.sub(
            r"^Master (?:the|an?) (?:end-to-end |complete )?playbook for (?=\w+ing\b)",
            "Learn all the steps in ",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(r"\bideation\b", "conception", line, flags=re.IGNORECASE)
        line = re.sub(r"\bprototyping\b", "prototype design", line, flags=re.IGNORECASE)
        line = re.sub(
            r"\bto real-world market impact\b",
            "to making a real impact on the market",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(r"\bend-to-end playbook\b", "complete guide", line, flags=re.IGNORECASE)
        line = re.sub(r"\bplaybook\b", "practical guide", line, flags=re.IGNORECASE)
        line = re.sub(
            r"\blaunching and scaling\b",
            "starting and developing",
            line,
            flags=re.IGNORECASE,
        )
        line = re.sub(r"\bstart-?ups?(?=[.,!?—–]|$)", _startup, line, flags=re.IGNORECASE)
        line = re.sub(r"(?<=\w)—(?=\w)", " — ", line)
    return _Line(line, prefix, suffix, native)


def translate_english(text: str, convert: Callable[[str], str]) -> str:
    """Keep one local inference batch. No transformed input goes to an online provider."""
    if not _CANDIDATE.search(text):
        return convert(text)
    lines = text.split("\n")
    rows = [_prepare(line) for line in lines]
    if all(row.content == line for row, line in zip(rows, lines)):
        return convert(text)
    batch = [row.content for row in rows if row.content.strip()]
    translated = convert("\n".join(batch)).split("\n") if batch else []
    if len(translated) != len(batch):
        # A broken worker's line mapping must never attach metadata to the wrong row.
        return convert(text)
    values = iter(translated)
    return "\n".join(
        row.render(next(values) if row.content.strip() else row.content) for row in rows
    )
