"""Exercise the glossary entry points without writing preferences or opening a window."""

import tkinter as tk
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from inkwing.config import settings
from inkwing.translate import engine as tr
from inkwing.ui.overlay import actions, controller
from inkwing.ui.overlay.card import ResultCardView
from tests.overlay_fixture import build_overlay


class GlossaryEntryTests(TestCase):
    def setUp(self):
        self.app = build_overlay()
        self.dialog = self.enterContext(patch.object(controller, "GlossaryDialog"))
        self.enterContext(patch.object(settings, "read_flag", return_value=False))
        self.available = self.enterContext(patch.object(actions.offline, "installed", return_value=True))
        self.app.menus.menu.open = Mock(return_value="break")
        self.app.session.answer = "译文"
        self.app.session.show = True
        self.card = object.__new__(ResultCardView)
        self.card.actions = self.app
        self.card.session = self.app.session
        self.card._body = body = Mock()
        body.index.return_value = "1.0"
        body.tag_names.return_value = ("sel",)
        body.bbox.return_value = (5, 5, 12, 15)
        body.get.return_value = " Copilot "
        self.event = SimpleNamespace(x=9, y=8, x_root=209, y_root=108)

    def preferences(self):
        return {row["label"]: row for row in self.app.menus.preference_rows() if "label" in row}

    def test_preferences_share_a_single_editor_and_do_not_resend_text(self):
        app = self.app
        show = self.preferences()["术语扩展"]["command"]
        show()
        self.assertIs(self.dialog.call_args.args[2], app.workers.glossary)
        hooks = self.dialog.call_args.kwargs
        show()
        self.dialog.assert_called_once()
        self.dialog.return_value.present.assert_called_once()
        self.assertFalse(app.can_focus_card())
        hooks["on_apply"]("new")
        app.workers.set_glossary.assert_called_once_with("new")
        app.workers.submit.assert_not_called()
        app.stop(keep_settings=True)
        self.dialog.return_value.close.assert_not_called()
        app.cancel_selection()
        self.dialog.return_value.close.assert_called_once()
        hooks["on_close"]()
        self.assertIsNone(app.settings_dialog)

    def test_tech_online_changes_only_future_automatic_requests(self):
        app = self.app
        app.policy = controller.OverlayPolicy(persist=True)
        def choices():
            return {row["label"]: row for row in app.menus.automatic_rows()}

        row = choices()["技术长文优先在线"]
        self.assertEqual(row["detail"], "失败转本机")
        self.assertFalse(row["selected"])
        with patch.object(settings, "write_flag") as write:
            row["command"]()
            write.assert_called_once_with(settings.TECH_ONLINE, True)
        self.assertFalse(app.workers.method_calls)
        self.available.return_value = False
        self.assertNotIn("技术长文优先在线", choices())
        self.available.return_value = True
        for app.session.engine in (tr.OFFLINE_PACK, tr.OCR_ONLY, tr.GOOGLE, tr.CUSTOM):
            self.assertNotIn("技术长文优先在线", choices())

    def test_shift_drag_resets_the_selection_without_moving_the_card(self):
        event = self.event
        event.state, event.type, event.widget = 1, tk.EventType.ButtonPress, self.card._body
        self.assertEqual(self.card._drag(event), "break")
        self.card._body.tag_remove.assert_called_once_with("sel", "1.0", "end")
        event.type = tk.EventType.Motion
        self.assertIsNone(self.card._drag(event))
        self.assertFalse(self.app.drag.active)

    def test_plain_right_click_and_empty_space_still_bubble_to_dismiss(self):
        body = self.card._body
        body.tag_names.return_value = ()
        self.assertIsNone(self.card._selected_menu(self.event))
        body.tag_names.return_value = ("sel",)
        body.bbox.return_value = (5, 5, 2, 15)
        self.assertIsNone(self.card._selected_menu(self.event))
        self.app.menus.menu.open.assert_not_called()

    def test_original_selection_is_captured_before_focus_changes(self):
        session = self.app.session
        self.app.open_glossary = Mock()
        for session.show, session.engine in [(False, tr.AUTO), (True, tr.OCR_ONLY)]:
            self.assertEqual(self.card._selected_menu(self.event), "break")
            rows, _, x, y = self.app.menus.menu.open.call_args.args
            self.assertEqual((x, y), (209, 108))
            self.assertEqual([r["label"] for r in rows], ["保留原文", "指定译法…"])
            session.show = True
            rows[0]["command"]()
            self.app.open_glossary.assert_called_with(source="Copilot", keep=True)
            rows[1]["command"]()
            self.app.open_glossary.assert_called_with(source="Copilot")

    def test_translated_selection_prefills_only_the_target(self):
        self.card._body.get.return_value = "译文"
        self.assertEqual(self.card._selected_menu(self.event), "break")
        row, = self.app.menus.menu.open.call_args.args[0]
        self.assertEqual(row["label"], "加入个人词典…")
        row["command"]()
        self.assertEqual(self.dialog.call_args.kwargs["source"], "")
        self.assertEqual(self.dialog.call_args.kwargs["target"], "译文")
