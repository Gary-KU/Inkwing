"""Validate each locally refined paragraph before replacing the fast result."""

import re
import unicodedata
from collections import Counter
from collections.abc import Callable

from inkwing.platform.chinese import simplified
from inkwing.translate.terms import TermIndex
from inkwing.translate.transport import Unavailable

# Keep together signs, decimal versions, percentages, ratios, dates and times.
_NUMBERS = re.compile(
    r"(?<![A-Za-z0-9_])(?:[vV](?=\d)|[+−-])?"
    r"\d+(?:[,，]\d{3})*(?:[./:．／：-]\d+)*(?:[ \t]*[%％‰])?"
)


def _facts(text: str) -> Counter[str]:
    return Counter(
        unicodedata.normalize("NFKC", hit[0]).replace(",", "").replace(" ", "")
        .replace("\t", "").replace("−", "-").lower()
        for hit in _NUMBERS.finditer(text)
    )


def numbers_match(source: str, translated: str) -> bool:
    """Check literal numerical values before a background result replaces a quick translation."""
    return _facts(source) == _facts(translated)


def translation_has_prose(source: str, translated: str, target: str) -> bool:
    """Reject an obvious source echo or truncated output without requiring a term's exact spelling."""
    source_pattern, target_pattern = (
        (r"[A-Za-z]{2,}", r"[一-鿿]") if target == "zh-CN" else (r"[一-鿿]", r"[A-Za-z]")
    )
    source_count = len(re.findall(source_pattern, source))
    return bool(translated.strip()) and (
        source_count < 6 or len(re.findall(target_pattern, translated)) >= max(3, source_count // 4)
    )


def revise(
    text: str, target: str, terms: TermIndex | None,
    infer: Callable[[str, str, tuple[tuple[str, str], ...], bool], str],
) -> str:
    """Keep natural input; retry once with a stricter numerical instruction."""
    literal = terms.prepare(text, target) if terms is not None else None
    if literal and literal.complete:
        return literal.restore(literal.query)
    glossary = terms.matched_terms(text, target) if terms is not None else ()
    facts = _facts(text)
    for recheck in (False, True):
        reply = infer(text, target, glossary, recheck).strip()
        if target == "zh-CN":
            reply = simplified(reply)
        if not reply or _facts(reply) != facts:
            continue
        if not translation_has_prose(text, reply, target):
            raise Unavailable("精译可能不完整，已保留当前结果")
        return reply
    if not reply:
        raise Unavailable("精译可能不完整，已保留当前结果")
    raise Unavailable("精译改动了数字，已保留当前结果")
