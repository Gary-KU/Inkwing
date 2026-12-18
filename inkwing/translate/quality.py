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


def schedule_parts(line: str) -> tuple[str, str] | None:
    """Return the formatted date prefix and untouched venue for exact glossary matches."""
    if match := _DATE.fullmatch(line):
        if (schedule := _schedule(match)) and schedule.content:
            return schedule.prefix, schedule.content
    return None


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


_ENGINEERING = (
    r"gpu|cpu|api|llms?|patch(?:es)?|tokens?|repositor(?:y|ies)|software|codebase|runtime|"
    r"debugging|vllm|deepseek|inference|decoding|compiler|kernel|database|firmware|"
    r"programming|algorithms?|rollback|framework|datasets?"
)
_TECH_SIGNAL = re.compile(
    rf"\b(?:({_ENGINEERING})|repos?|retries|retry|tests?|compiling|latency|"
    r"benchmarks?|models?|weights|server)\b",
    re.ASCII,
)


def technical_english(text: str) -> bool:
    """Require substantial prose, two distinct signals and one specific technical term."""
    if len(text) < 180 or len(re.findall(r"[A-Za-z]{2,}", text)) < 28:
        return False
    specific = False
    seen = set()
    for hit in _TECH_SIGNAL.finditer(text.lower()):
        specific |= bool(hit[1])
        seen.add(hit[0].removesuffix("s"))
        if specific and len(seen) >= 2:
            return True
    return False


_BREAK = re.compile(r"(?<=[.!?]) +(?=[A-Z])")
_CODE = re.compile(r"[{};_=\x60\\]|https?://|^\s*(?:[#>$]|\[?\d+:\d+)")
# Prefer concrete software senses over sports, weight or competition terminology.
_SOFTWARE = (
    (r"\bwith (?=\[T\d+\] on )", "using "),
    (r"\bkept the weights frozen\b", "kept the model parameters unchanged"),
    (r"\brunner (?=graded|evaluated|checked|tested)", "program "),
    (r"\bgraded the code\b", "evaluated the code"),
    (r"\bjudge (?=that|which)", "evaluator "),
    (r"\bper miss\b", "for each failure"),
    (r"(?<=Hz )CPU/GPU caps\b", "CPU/GPU frequency limits"),
    (r"\bfixed retries\b", "a fixed retry rule"),
    (r"\bunchanged retries\b", "unchanged retry attempts"),
    (r"\bfroze (?=the (?:winner|best|selected|chosen|winning)\b)", "locked in "),
    (r"\bfresh ones\b", "new ones"),
    (r"\bgreedy decoding got\b", "greedy decoding achieved"),
    (r"\brepo searches\b", "source code searches"),
    (r"\bsource excerpts\b", "source code snippets"),
    (r"(?<=\d )issues\b", "problems"),
    (r"\bran (selected |all )?tests locally\b", r"ran \1tests on the local machine"),
    (r"\bgrading time\b", "evaluation time"),
    (r"\bfixed the rule\b", "corrected the rule"),
)
_SOFTWARE_RULES = tuple((re.compile(pattern), word) for pattern, word in _SOFTWARE)


def _sentences(text: str) -> list[str]:
    """Bound decoder context without splitting version numbers, initials or abbreviations."""
    start = 0
    parts = []
    for boundary in _BREAK.finditer(text):
        if re.search(r"\b(?:[A-Z]|Mr|Ms|Mrs|Dr|Prof|No|St|Fig|e\.g|i\.e)\.$", text[start:boundary.start()]):
            continue
        parts.append(text[start:boundary.start()])
        start = boundary.end()
    return [*parts, text[start:]]


def _technical_senses(source: str, value: str) -> str:
    """Resolve ambiguous Chinese senses only when the source supplies evidence."""
    if re.search(r"\brepositor(?:y|ies)\b", source, re.I):
        value = re.sub(r"储存库|存储库|储存器|存储器", "代码仓库", value)
    if "greedy decoding" in source:
        value = value.replace("贪婪的解码", "贪心解码").replace("贪婪解码", "贪心解码")
    if re.search(r"\b(?:retry|retries)\b", source):
        value = value.replace("复试", "重试").replace("检讨", "审查")
        if re.search(r"\b(?:test|last|final) set\b", source):
            value = value.replace("最后一集", "最后一组测试")
    return value


def _technical_batch(text: str, convert: Callable[[str], str]) -> str:
    batch = []
    groups = []
    for line in text.split("\n"):
        bullet = "• " if line.startswith("• ") else ""
        content = line.removeprefix(bullet)
        prose = not _CODE.search(content)
        if prose:
            # Resolve omitted count nouns only when the paragraph states the antecedent.
            if re.search(r"\b\d+ (?:\w+ )?issues\b", content):
                content = re.sub(r"(\d+) fresh ones\b", r"\1 new problems", content)
            for pattern, replacement in _SOFTWARE_RULES:
                content = pattern.sub(replacement, content)
        begin = len(batch)
        if content.strip():
            batch.extend(_sentences(content) if prose else [content])
        groups.append((bullet, begin, len(batch), prose))
    values = convert("\n".join(batch)).split("\n")
    if len(values) != len(batch) or not all(v.strip() for v in values):
        return convert(text)
    rows = []
    for bullet, begin, end, prose in groups:
        parts = []
        for i in range(begin, end):
            value = values[i].strip()
            if prose:
                value = _technical_senses(batch[i], value)
                if batch[i].endswith(".") and not value.endswith(("。", "!", "！", "?", "？", "…")):
                    value = value.rstrip(".") + "。"
                value = re.sub(r"(?<=[一-鿿0-9%]), *(?=[一-鿿])", "，", value)
                value = re.sub(r"(?<=\d) */ *(?=\d)", "/", value)
                value = re.sub(r"(?<=[一-鿿]) *, *(?=\d)|(?<=/\d\d), *(?=\d)", "，", value)
                value = re.sub(r"(?<=\d) +%", "%", value)
            parts.append(value)
        rows.append(bullet + "".join(parts))
    return "\n".join(rows)


def translate_english(
    text: str, convert: Callable[[str], str], *, technical: bool = False
) -> str:
    """Keep one local inference batch. No transformed input goes to an online provider."""
    if technical:
        return _technical_batch(text, convert)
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
