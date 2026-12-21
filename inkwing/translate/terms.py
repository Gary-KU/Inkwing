"""Match literal terms locally and restore them without exposing the dictionary to providers."""

import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

from inkwing.translate.glossary import Term, key_for
from inkwing.translate.quality import schedule_parts

_CJK = re.compile("[一-鿿]")
_TAG = re.compile(r"[\[［【][ \t]*[TtＴｔ][ \t]*(\d{1,6})[ \t]*[\]］】]")
# A glossary is not a source-code rewriter. Leave endpoints, paths and email addresses alone.
_LITERAL = re.compile(
    r"""(?:[a-zA-Z][\w+.-]{0,15}://|www\.)[^\s<>"']+"""
    r"|(?<![\w.+-])[\w.+-]+@[\w.-]+\.\w+"
    r"|(?:[A-Za-z]:[\\/]|(?:\.{0,2}/))[\w./\\+-]+"
    r"|\b[\w.-]+\.(?:com|org|net|io|dev|exe|bin|py|js|html|dll|cpp|ini|md|json|dts|xml)\b",
    re.IGNORECASE,
)
# A brand's version and edition belong with its name, including release numbers.
_VERSION = re.compile(
    r" +[vV]?\d{1,3}(?:\.\d+){1,3}(?: +(Flash|Pro|Max|Mini|Turbo|Lite|Ultra|Plus))?"
    r"(?: +\d{4,8})?(?!\w|\.\d)"
)


def slots_intact(part: str, value: str) -> bool:
    """A provider segment can contain an arbitrary subset of a batch's slots."""
    if "[T" not in part:
        return True
    ids = sorted(int(m[1]) for m in _TAG.finditer(part))
    return not ids or ids == sorted(int(m[1]) for m in _TAG.finditer(value))


def _word(char: str) -> bool:
    return char.isascii() and (char.isalnum() or char == "_")


@dataclass(frozen=True, slots=True)
class Plan:
    """A request-local mapping. Only query may cross the translation boundary."""

    query: str
    values: tuple[str, ...]
    complete: bool
    chinese: bool

    def valid(self, reply: str) -> bool:
        """Allow reordered terms, never lost, duplicated or invented identifiers."""
        ids = [int(hit[1]) for hit in _TAG.finditer(reply)]
        return sorted(ids) == list(range(1, len(self.values) + 1))

    def local_query(self) -> str:
        # In a headline OPUS frequently interprets the imperative as a person's title.
        if self.chinese:
            return re.sub(r"(?im)(^|[:：] *)master +(?=\[T\d+\])", r"\1Learn to use ", self.query)
        return self.query

    def retry_local(self, convert: Callable[[str], str]) -> str:
        """Use the offline worker's protected hex literals only if the decoder lost a slot."""
        prefix = "0xFEDA"
        while prefix.lower() in self.query.lower():
            prefix += "0"
        protected = _TAG.sub(lambda m: f" {prefix}{m[1]} ", self.query)
        translated = convert(protected)
        return re.sub(rf" *{prefix}(\d+)\b *", r"[T\1]", translated)

    def restore(self, reply: str) -> str:
        if not self.valid(reply):
            raise ValueError("Incomplete glossary response")

        def replace(hit: re.Match[str]) -> str:
            text = self.values[int(hit[1]) - 1]
            left, right = reply[hit.start() - 1:hit.start()], reply[hit.end():hit.end() + 1]
            if self.chinese and text:
                if _CJK.fullmatch(left) and _word(text[0]):
                    text = " " + text
                if _CJK.fullmatch(right) and _word(text[-1]):
                    text += " "
            return text

        # One substitution pass: a saved target containing a tag is still plain text.
        return _TAG.sub(replace, reply)


class TermIndex:
    """Build once on preference changes. Work per candidate is bounded by term length."""

    def __init__(self, entries: Iterable[Term]):
        self._lookup: dict[tuple[bool, str], Term] = {}
        lengths: dict[tuple[bool, str], set[int]] = defaultdict(set)
        for entry in entries:
            word = key_for(entry.source)
            chinese = not bool(_CJK.search(word))
            self._lookup[chinese, word] = entry
            lengths[chinese, word[0]].add(len(word))
        self._lengths = {key: sorted(sizes, reverse=True) for key, sizes in lengths.items()}

    def _find(self, text: str, chinese: bool) -> Iterator[tuple[int, int, str]]:
        folded = key_for(text)
        intervals = iter(_LITERAL.finditer(text))
        literal = next(intervals, None)
        pos = 0
        while pos < len(text):
            if literal is not None and pos >= literal.start():
                pos = literal.end()
                literal = next(intervals, None)
                continue
            if pos and _word(text[pos]) and _word(text[pos - 1]):
                pos += 1
                continue
            for size in self._lengths.get((chinese, folded[pos]), ()):
                end = pos + size
                if end > len(text) or (literal is not None and end > literal.start()):
                    continue
                if end < len(text) and _word(text[end - 1]) and _word(text[end]):
                    continue
                term = self._lookup.get((chinese, folded[pos:end]))
                if not term:
                    continue
                original = text[pos:end]
                # Avoid matching ordinary lower-case words as upper-case abbreviations.
                if term.source.isupper() and len(term.source) <= 6 and original != term.source:
                    continue
                if chinese and term.target is None and (version := _VERSION.match(text, end)):
                    end = version.end()
                    original = text[pos:end]
                yield pos, end, term.target if term.target is not None else original
                pos = end
                break
            else:
                pos += 1

    def matched_terms(self, text: str, target: str) -> tuple[tuple[str, str], ...]:
        """Return only literal mappings matched in this request, in source order."""
        if target not in ("zh-CN", "en") or not self._lookup:
            return ()
        return tuple(dict.fromkeys(
            (line[start:end], value)
            for line in text.split("\n")
            for start, end, value in self._find(line, target == "zh-CN")
        ))

    def prepare(
        self, text: str, target: str, *, literals: re.Pattern[str] | None = None
    ) -> Plan | None:
        if (not self._lookup and literals is None) or target not in ("zh-CN", "en") or _TAG.search(text):
            return None
        chinese = target == "zh-CN"
        values: list[str] = []
        complete = True
        rows = []
        for line in text.split("\n"):
            matches = list(self._find(line, chinese))
            # A matched venue and its calendar metadata can stay entirely on this PC.
            parts = schedule_parts(line) if chinese and matches else None
            if parts and len(matches) == 1 and matches[0][:2] == (len(line) - len(parts[1]), len(line)):
                matches = [(0, len(line), parts[0] + matches[0][2])]
            elif literals is not None:
                numbers = []
                i = 0
                for hit in literals.finditer(line):
                    start, end = hit.span()
                    while i < len(matches) and matches[i][1] <= start:
                        i += 1
                    if i == len(matches) or matches[i][0] >= end:
                        numbers.append((start, end, hit[0]))
                matches = sorted((*matches, *numbers))
            if not matches:
                rows.append(line)
                if any(c.isalpha() for c in line):
                    complete = False
                continue
            chunks = []
            cursor = 0
            for start, end, value in matches:
                gap = line[cursor:start]
                if any(c.isalpha() for c in gap):
                    complete = False
                values.append(value)
                chunks.extend((gap, f"[T{len(values)}]"))
                cursor = end
            tail = line[cursor:]
            if any(c.isalpha() for c in tail):
                complete = False
            rows.append("".join(chunks) + tail)
        return Plan("\n".join(rows), tuple(values), complete, chinese) if values else None
