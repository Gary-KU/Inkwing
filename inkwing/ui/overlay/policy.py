"""Per-window permissions. Smoke runs use the same views with side effects disabled."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class OverlayPolicy:
    persist: bool = True
    focus: bool = True
    dismiss_on_click: bool = True
    wheel: bool = True
