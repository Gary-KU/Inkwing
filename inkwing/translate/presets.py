"""Read-only styles for LLM translation. Presets carry no executable content."""

from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class Preset:
    label: str
    prompt_hint: str
    suggested_glossaries: tuple[str, ...] = ()


PRESETS = MappingProxyType({
    "general": Preset("通用", ""),
    "research": Preset(
        "科研",
        "Use formal research prose. Preserve claims, uncertainty, comparators, citations and the "
        "association of each result with its experiment or round.",
        ("research",),
    ),
    "software": Preset(
        "软件文档",
        "Use idiomatic software documentation. Preserve commands, identifiers, file paths and "
        "the distinction between a requirement, observed behavior and a recommendation.",
        ("software", "ai"),
    ),
    "hardware": Preset(
        "芯片嵌入式",
        "Use precise engineering-manual language. Preserve register names, pins, units, limits, "
        "active-low signals and whether a value is required or typical.",
        ("electronics", "embedded"),
    ),
})
