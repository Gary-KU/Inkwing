"""Assemble the production coordinator with inert Tk and Windows boundaries."""

from queue import SimpleQueue
from unittest.mock import Mock, patch

from crow_overlay_app.config import view_modes
from crow_overlay_app.platform import shortcut, wheel
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.ui.overlay import controller, surface


def build_overlay(
    session: TranslationSession | None = None, *, lock: wheel.WheelLock | None = None,
    captures: shortcut.CaptureSwitch | None = None,
) -> controller.OverlayController:
    """Share one real session across the coordinator, drag, layout and worker flow."""
    root = Mock()
    workers = Mock(results=SimpleQueue(), service=None)
    with (
        patch.object(controller, "SelectionPicker"),
        patch.object(surface, "floating_window", side_effect=[Mock(), Mock(), Mock()]),
        patch.object(surface.tk, "Label"),
        patch.object(surface.tk, "Canvas"),
        patch.object(surface.settings, "scroll_mode", return_value=surface.settings.SCROLL_DISMISS),
        patch.object(view_modes, "capture_enabled", return_value=False),
        patch.object(controller, "ToolbarView"),
        patch.object(controller, "ResultCardView"),
        patch.object(controller, "AppHost"),
        patch.object(controller, "theme_name", return_value=None),
    ):
        app = controller.OverlayController(
            root, session=session or TranslationSession(tr.AUTO, view_modes.REPLACE),
            workers=workers, captures=captures or Mock(), wheel_lock=lock or Mock(),
            policy=controller.OverlayPolicy(persist=False),
        )
    app.surface.window.winfo_ismapped.return_value = False
    app.card.visible.return_value = False
    app.card.history_visible.return_value = False
    return app
