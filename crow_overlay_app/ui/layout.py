"""Geometry for a translation panel and toolbar around a screen selection."""

from crow_overlay_app.platform.win32 import Rect

Point = tuple[int, int]

GAP = 12


def _clamp(x, low, high):
    return max(low, min(x, high))


def _slots(region: Rect, area: Rect, size: Point):
    """Allowed top-left ranges above, below, right and left of the selection."""
    x, y, right, bottom = region
    work_left, work_top, work_right, work_bottom = area
    width, height = size
    limits = (
        (work_left, work_top, work_right - width, min(work_bottom, y - GAP) - height),
        (work_left, max(work_top, bottom + GAP), work_right - width, work_bottom - height),
        (max(work_left, right + GAP), work_top, work_right - width, work_bottom - height),
        (work_left, work_top, min(work_right, x - GAP) - width, work_bottom - height),
    )
    for side, (min_x, min_y, max_x, max_y) in enumerate(limits):
        if min_x <= max_x and min_y <= max_y:
            yield side, ((min_x, max_x), (min_y, max_y))


def layout(
    region: Rect, area: Rect, panel_size: Point, bar_size: Point, pinned: Point | None = None
) -> tuple[Point, Point] | None:
    """Return panel and bar origins, or None when there is no clear placement."""
    x, y, right, bottom = region

    def center(size):
        return (x + right - size[0]) // 2, (y + bottom - size[1]) // 2

    panel_target = center(panel_size)
    bar_target = pinned if pinned is not None else center(bar_size)
    best = result = None
    for panel_side, panel in _slots(region, area, panel_size):
        for bar_side, bar in _slots(region, area, bar_size):
            # Prefer vertical pairs, then a vertical stack, then side placement.
            rank = {(0, 1): 0, (1, 0): 1}.get(
                (panel_side, bar_side), 2 + (panel_side >= 2) + (bar_side >= 2)
            )
            # The rectangles must be separated on at least one axis. Reserve
            # enough space on that axis before clamping the preferred origins.
            for axis, sign in ((1, 1), (1, -1), (0, 1), (0, -1)):
                panel_position = [_clamp(v, *slot) for v, slot in zip(panel_target, panel)]
                bar_position = [_clamp(v, *slot) for v, slot in zip(bar_target, bar)]
                delta = GAP + (panel_size if sign == 1 else bar_size)[axis]
                if sign == 1:
                    lo, hi = panel[axis][0], bar[axis][1]
                else:
                    lo, hi = -panel[axis][1], -bar[axis][0]
                if hi - lo < delta:
                    continue
                panel_axis, bar_axis = sign * panel_position[axis], sign * bar_position[axis]
                if pinned is not None:
                    bar_axis = max(bar_axis, lo + delta)
                    panel_axis = min(panel_axis, bar_axis - delta)
                else:
                    panel_axis = min(panel_axis, hi - delta)
                    bar_axis = max(bar_axis, panel_axis + delta)
                panel_position[axis], bar_position[axis] = sign * panel_axis, sign * bar_axis
                panel_distance = sum(abs(i - j) for i, j in zip(panel_position, panel_target))
                bar_distance = sum(abs(i - j) for i, j in zip(bar_position, bar_target))
                score = (
                    bar_distance if pinned is not None else 0,
                    rank,
                    panel_distance,
                    bar_distance,
                )
                if best is None or score < best:
                    best, result = score, (tuple(panel_position), tuple(bar_position))
    return result


def resize(region: Rect, area: Rect, edge: str, dx: int, dy: int) -> Rect:
    """Apply a drag relative to the initial rectangle, in desktop coordinates."""
    if edge not in ("move", "n", "s", "w", "e", "ne", "nw", "se", "sw"):
        raise ValueError(edge)
    work_left, work_top, work_right, work_bottom = area
    x, y, right, bottom = region
    min_w, min_h = min(24, work_right - work_left), min(12, work_bottom - work_top)
    width, height = (
        _clamp(right - x, min_w, work_right - work_left),
        _clamp(bottom - y, min_h, work_bottom - work_top),
    )
    x = _clamp(x + (dx if edge == "move" else 0), work_left, work_right - width)
    y = _clamp(y + (dy if edge == "move" else 0), work_top, work_bottom - height)
    right, bottom = x + width, y + height
    if edge == "move":
        return x, y, right, bottom
    if "w" in edge:
        x = _clamp(x + dx, work_left, right - min_w)
    if "e" in edge:
        right = _clamp(right + dx, x + min_w, work_right)
    if "n" in edge:
        y = _clamp(y + dy, work_top, bottom - min_h)
    if "s" in edge:
        bottom = _clamp(bottom + dy, y + min_h, work_bottom)
    return x, y, right, bottom
