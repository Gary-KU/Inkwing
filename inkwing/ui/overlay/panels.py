"""Position related top-level windows in physical pixels, preserving capture affinity."""

from collections.abc import Callable

from inkwing.config import view_modes
from inkwing.config.language import ui
from inkwing.platform import win32
from inkwing.translate.session import TranslationSession
from inkwing.ui.overlay.card import ResultCardView
from inkwing.ui.overlay.placement import dock, place, workarea
from inkwing.ui.overlay.surface import OverlaySurface
from inkwing.ui.overlay.toolbar import ToolbarView


class PanelLayout:
    """Place the hint, compact projection or paired toolbar and card together."""

    def __init__(
        self, session: TranslationSession, toolbar: ToolbarView,
        card: ResultCardView, surface: OverlaySurface, *,
        pending_note: Callable[[], str], paint: Callable[[], None],
        can_focus: Callable[[], bool],
    ) -> None:
        self.pending_note, self.paint, self.can_focus = pending_note, paint, can_focus
        self.session = session
        self.toolbar, self.card, self.surface = toolbar, card, surface
        self.suspended = False

    def suspend(self) -> bool:
        """Hide the desktop overlays while a separate settings window is active."""
        restore_home = self.session.phase == "idle" and self.toolbar.window.winfo_ismapped()
        self.suspended = True
        self.toolbar.reset_interaction()
        self.toolbar.window.withdraw()
        self.surface.hide_layer()
        self.card.hide()
        return bool(restore_home)

    def place_bar(self, x: int, y: int, size: tuple[int, int]) -> None:
        if not self.suspended:
            self.toolbar.show(x, y, size)
            self.surface.apply_capture(self.toolbar.window)

    def position(self, x: int, y: int) -> None:
        left, top, width, height = win32.virtual_screen()
        size = self.toolbar.tool_layout(compact=False).size
        self.place_bar(
            max(left, min(x, left + width - size[0])),
            max(top, min(y, top + height - size[1])),
            size,
        )

    def dock_bar(self) -> None:
        region = self.session.region
        size = self.toolbar.tool_layout().size
        pos = dock(region, *size, workarea(region), self.session.pinned, center=self.session.compact)
        if self.session.compact:
            self.place_bar(*pos, size)
        else:
            self.position(*pos)

    def layer(self, status: str) -> bool:
        size = self.toolbar.tool_layout(compact=True).size
        pos = self.surface.draw_layer(size, status)
        if pos is None:
            return False
        self.place_bar(*pos, size)
        self.toolbar.window.lift()
        return True

    def place_card(self, width: int, height: int, gap: int) -> None:
        if self.suspended:
            return
        region = self.session.region
        bar_w, bar_h = size = self.toolbar.tool_layout().size
        left, top = dock(
            region, width, height + bar_h + gap, workarea(region), self.session.pinned,
            center=self.session.compact,
        )
        self.place_bar(left + (width - bar_w) // 2, top, size)
        place(self.card.window, left, win32.window_rect(self.toolbar.window)[3] + gap, width, height)
        self.surface.apply_capture(self.card.window)
        self.card.window.lift()
        self.toolbar.window.lift()

    def display(self) -> None:
        """Prefer the requested projection and preserve full text when space is limited."""
        if self.suspended or self.session.phase != "run" or self.session.region is None:
            return
        self.session.compact = True
        if self.session.showing_ocr:
            self.surface.hide_layer()
            if self.session.ocr_card and self.session.answer:
                self.card.draw_card(self.session.answer, ui("离线识别"))
            else:
                self.card.hide()
                self.dock_bar()
            self.paint()
            return
        if self.session.source_moved and self.session.view_mode != view_modes.CARD:
            self.surface.hide_layer()
            self.card.hide()
            self.dock_bar()
            self.paint()
            return
        status = self.pending_note()
        was_visible = self.surface.visible() or self.session.peeking
        if self.session.view_mode != view_modes.CARD and (self.session.layers or status):
            self.card.hide()
            if not self.session.show:
                self.surface.hide_layer()
                self.paint()
                return
            if self.layer(status):
                self.paint()
                if (
                    not was_visible
                    and not self.session.live
                    and self.can_focus()
                ):
                    self.toolbar.window.focus_force()
                return
        self.surface.hide_layer()
        if status:
            self.card.draw_card(self.session.original, status)
        else:
            self.card.draw_card(
                self.session.answer if self.session.show else self.session.original,
                ui("译文") if self.session.show else ui("原文"),
            )
        self.paint()
        if self.session.view_mode != view_modes.CARD and not status:
            self.card.show_tip(ui("空间不足，已显示全文"))

    def pin(self) -> None:
        self.session.locked = not self.session.locked
        self.session.pinned = win32.window_rect(self.toolbar.window)[:2] if self.session.locked else None
        if self.session.answer:
            self.display()
        self.paint()
        self.card.show_tip(ui("位置已固定") if self.session.locked else ui("自动避让"))

    def compare(self) -> None:
        if self.session.showing_ocr or (
            not self.session.answer and not (self.session.compact and self.pending_note())
        ):
            return
        self.session.show = not self.session.show
        self.display()

    def peek(self, on: bool) -> str:
        if self.session.showing_ocr:
            return "break"
        if (
            on
            and not self.session.peeking
            and self.session.show
            and (self.session.answer or (self.session.compact and self.pending_note()))
        ):
            self.session.peeking = True
            if self.surface.replacing():
                self.session.show = False
                self.surface.peek(True)
            else:
                self.compare()
        elif not on and self.session.peeking:
            self.session.peeking = False
            if not self.session.show:
                self.session.show = True
                if self.surface.replacing():
                    self.surface.peek(False)
                elif self.session.answer or self.pending_note():
                    self.display()
        return "break"

    def turn_page(self, delta: int) -> str | None:
        pages = self.toolbar.page_controls()
        if not pages or not self.surface.replacing() or not self.session.show:
            return
        if pages.turn(delta):
            self.surface.show_page(pages.image)
            self.toolbar.reset_bar()
            self.paint()
        return "break"
