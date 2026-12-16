"""Geometry for a translation panel and toolbar around a screen selection."""

GAP = 12


def _clamp(x, low, high):
    return max(low, min(x, high))


def _slots(region, area, size):
    """Allowed top-left ranges above, below, right and left of the selection."""
    x, y, r, b = region
    l, t, e, d = area
    w, h = size
    limits = ((l, t, e-w, min(d, y-GAP)-h),
              (l, max(t, b+GAP), e-w, d-h),
              (max(l, r+GAP), t, e-w, d-h),
              (l, t, min(e, x-GAP)-w, d-h))
    for side, (a, c, u, v) in enumerate(limits):
        if a <= u and c <= v:
            yield side, ((a, u), (c, v))


def layout(region, area, panel_size, bar_size, pinned=None):
    """Return panel and bar origins, or None when there is no clear placement."""
    x, y, r, b = region

    def center(size):
        return (x+r-size[0])//2, (y+b-size[1])//2

    panel_target = center(panel_size)
    bar_target = pinned if pinned is not None else center(bar_size)
    best = result = None
    for ps, panel in _slots(region, area, panel_size):
        for bs, bar in _slots(region, area, bar_size):
            # Prefer vertical pairs, then a vertical stack, then side placement.
            rank = {(0, 1): 0, (1, 0): 1}.get((ps, bs), 2 + (ps >= 2) + (bs >= 2))
            # The rectangles must be separated on at least one axis. Reserve
            # enough space on that axis before clamping the preferred origins.
            for axis, sign in ((1, 1), (1, -1), (0, 1), (0, -1)):
                p = [_clamp(v, *slot) for v, slot in zip(panel_target, panel)]
                q = [_clamp(v, *slot) for v, slot in zip(bar_target, bar)]
                delta = GAP + (panel_size if sign == 1 else bar_size)[axis]
                if sign == 1:
                    lo, hi = panel[axis][0], bar[axis][1]
                else:
                    lo, hi = -panel[axis][1], -bar[axis][0]
                if hi-lo < delta:
                    continue
                a, c = sign*p[axis], sign*q[axis]
                if pinned is not None:
                    c = max(c, lo+delta)
                    a = min(a, c-delta)
                else:
                    a = min(a, hi-delta)
                    c = max(c, a+delta)
                p[axis], q[axis] = sign*a, sign*c
                pd = sum(abs(i-j) for i, j in zip(p, panel_target))
                bd = sum(abs(i-j) for i, j in zip(q, bar_target))
                score = (bd if pinned is not None else 0, rank, pd, bd)
                if best is None or score < best:
                    best, result = score, (tuple(p), tuple(q))
    return result


def resize(region, area, edge, dx, dy):
    """Apply a drag relative to the initial rectangle, in desktop coordinates."""
    if edge not in ('move', 'n', 's', 'w', 'e', 'ne', 'nw', 'se', 'sw'):
        raise ValueError(edge)
    l, t, e, d = area
    x, y, r, b = region
    min_w, min_h = min(24, e-l), min(12, d-t)
    w, h = _clamp(r-x, min_w, e-l), _clamp(b-y, min_h, d-t)
    x = _clamp(x + (dx if edge == 'move' else 0), l, e-w)
    y = _clamp(y + (dy if edge == 'move' else 0), t, d-h)
    r, b = x+w, y+h
    if edge == 'move':
        return x, y, r, b
    if 'w' in edge:
        x = _clamp(x+dx, l, r-min_w)
    if 'e' in edge:
        r = _clamp(r+dx, x+min_w, e)
    if 'n' in edge:
        y = _clamp(y+dy, t, b-min_h)
    if 's' in edge:
        b = _clamp(b+dy, y+min_h, d)
    return x, y, r, b
