"""Immutable toolbar declarations, shared by rendering, hit testing and tips."""

from dataclasses import dataclass, replace
from functools import lru_cache
from math import isfinite
from typing import NamedTuple

from inkwing.config.view_modes import CARD, DUAL, REPLACE
from inkwing.ui.core.theme import px


class Rect(NamedTuple):
    """Half-open pixel bounds in the toolbar's local coordinate space."""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def center(self) -> tuple[float, float]:
        return (self.left + self.right) / 2, (self.top + self.bottom) / 2

    def contains(self, x: int, y: int) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


@dataclass(frozen=True, slots=True)
class Tool:
    """One tool with a logical slot width, not a screen coordinate."""

    name: str
    width: int
    label: str = ""
    hint: str = ""
    shortcut: str = ""


# Named sections keep the declaration order and all layout metrics together.
_END = (
    Tool("history", 42, hint="最近翻译"),
    Tool("menu", 40, hint="更多选项"),
    Tool("close", 45, hint="关闭"),
)
_HOME = (
    Tool("bird", 65, hint="更多选项"),
    Tool("single", 109, "单次", "单次翻译", "Alt X"),
    Tool("live", 145, "实时", "实时翻译", "Alt Shift X"),
    Tool("code", 108, "代码", "代码解读", "Alt C"),
    *_END,
)
_RUN = (
    Tool("bird", 60, hint="更多选项"),
    Tool("lang", 136, hint="翻译方向"),
    Tool("swap", 43, hint="互换翻译方向"),
    Tool("retry", 71, "重译", "重新翻译"),
    Tool("pin", 57, "固定", "固定位置"),
    Tool("code", 60, "代码", "代码解读"),
    *_END,
)
_PICK = (_HOME[0], Tool("", sum(t.width for t in _HOME[1:-1])), _END[-1])
_COMPACT = (
    Tool(REPLACE, 54, "原位", REPLACE),
    Tool(DUAL, 50, "双语", DUAL),
    Tool(CARD, 54, "卡片", CARD),
    Tool("retry", 37, hint="重新翻译"),
    Tool("copy", 34, hint="复制译文"),
    Tool("capture", 34, hint="截图保留译文"),
    Tool("refine", 34, hint="本机长文精译"),
    Tool("menu", 34, hint="更多选项"),
    Tool("close", 39, hint="结束本次翻译  Esc"),
)
_OCR_VIEWS = (
    Tool(REPLACE, 79, "原文", "原文"),
    Tool(CARD, 79, "卡片", CARD),
)
_VIEW_SPAN = sum(tool.width for tool in _COMPACT[:3])
_PAGER = (
    Tool("prev", 48, hint="上一页  ←"),
    Tool("next", 48, hint="下一页  →"),
    Tool("", 6),
)


@dataclass(frozen=True, slots=True)
class PlacedTool:
    item: Tool
    rect: Rect

    @property
    def name(self) -> str:
        return self.item.name


@dataclass(frozen=True, slots=True)
class ToolbarLayout:
    """Only emitted rectangles participate in input. Spacers are never targets."""

    phase: str
    compact: bool
    scale: float
    page_index: int
    page_count: int
    width: int
    height: int
    tools: tuple[PlacedTool, ...]

    @property
    def size(self) -> tuple[int, int]:
        return self.width, self.height

    def rect(self, name: str) -> Rect:
        for tool in self.tools:
            if tool.name == name:
                return tool.rect
        raise KeyError(name)

    def hit(self, x: int, y: int | None = None) -> str:
        if y is None:
            y = self.height // 2
        for tool in self.tools:
            if tool.rect.contains(x, y):
                return (
                    "" if self.phase in ("pick", "waiting") and tool.name == "bird" else tool.name
                )
        return ""

    def hint(
        self,
        name: str,
        *,
        live: bool = False,
        paused: bool = False,
        capture: bool = False,
        copied: bool = False,
        waiting: bool = False,
        refining: bool = False,
    ) -> str:
        """Use the label attached to the displayed item and its current state."""
        for tool in self.tools:
            if tool.name != name:
                continue
            if name == "retry":
                if live:
                    return "继续实时翻译" if paused else "暂停实时翻译"
                if waiting:
                    return "正在翻译…"
            if name == "refine" and refining:
                return "停止本机精译"
            if name == "capture":
                return tool.item.hint + (" · 已开启" if capture else " · 已关闭")
            if name == "copy" and copied:
                return "已复制 ✓" if tool.item.hint == "复制原文" else "已复制译文"
            return tool.item.hint
        return ""

    def tip_position(
        self,
        name: str,
        size: tuple[int, int],
        bar: tuple[int, int, int, int],
        area: tuple[int, int, int, int],
        *,
        above: bool = False,
    ) -> tuple[int, int]:
        """Anchor above or below the tool's midpoint, including any pager."""
        width, height = size
        left, top, right, bottom = area
        gap = px(6, self.scale)
        center, _ = self.rect(name).center
        x = bar[0] + int(center - width / 2)
        below_y = bar[3] + gap
        above_y = bar[1] - gap - height
        y = above_y if above or below_y + height > bottom else below_y
        if y < top:
            y = below_y
        return max(left, min(x, right - width)), max(top, min(y, bottom - height))


@lru_cache(64)
def layout(
    phase: str,
    *,
    compact: bool = False,
    scale: float = 1.0,
    page_index: int = 0,
    page_count: int = 1,
    ocr: bool = False,
    message: bool = False,
    source_line: bool = False,
) -> ToolbarLayout:
    """Lay out a logical row, rounding cumulative edges only once at fractional DPI."""
    if not isfinite(scale) or scale <= 0:
        raise ValueError("scale must be a positive finite number")
    if compact:
        views, actions = _COMPACT[:3], _COMPACT[3:]
        if ocr:
            views = _OCR_VIEWS
            actions = tuple(
                Tool(tool.name, tool.width, hint="复制原文") if tool.name == "copy" else tool
                for tool in actions
            )
        if message:
            views = (Tool("", _VIEW_SPAN),)
        tools = (*views, *actions)
        if page_count > 1:
            tools = (*_PAGER, *tools)
    else:
        tools = {"idle": _HOME, "pick": _PICK, "waiting": _PICK, "run": _RUN}[phase]
    height = px(40 if compact else 62, scale)
    row = arrange(
        tools,
        height=height,
        scale=scale,
        phase=phase,
        compact=compact,
        page_index=page_index,
        page_count=page_count,
    )
    if compact and source_line and not ocr and not message:
        # Captions do not intercept clicks intended for the display toggles.
        view_bottom = px(27, scale)
        row = replace(row, tools=tuple(
            replace(tool, rect=tool.rect._replace(bottom=view_bottom))
            if tool.name in (REPLACE, DUAL, CARD) else tool
            for tool in row.tools
        ))
    return row


def arrange(
    tools: tuple[Tool, ...],
    *,
    height: int,
    scale: float,
    phase: str = "hud",
    compact: bool = False,
    page_index: int = 0,
    page_count: int = 1,
) -> ToolbarLayout:
    """Accumulate logical slot widths once for the HUD and all translation bars."""
    result = []
    cursor = 0
    left = 0
    for item in tools:
        cursor += item.width
        right = px(cursor, scale)
        if item.name:
            result.append(PlacedTool(item, Rect(left, 0, right, height)))
        left = right
    return ToolbarLayout(phase, compact, scale, page_index, page_count, left, height, tuple(result))
