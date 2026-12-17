"""Check draft routing without opening a browser, email app or real clipboard."""

import gc
import tkinter as tk
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from crow_overlay_app.config import language
from crow_overlay_app.ui.dialogs import feedback
from crow_overlay_app.ui.host import AppHost


class FeedbackTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        gc.collect()

    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.host = AppHost(self.root, self.root.quit)
        self.addCleanup(self.host.close)
        self.enterContext(patch.object(tk.Toplevel, "deiconify"))
        self.enterContext(patch.object(tk.Toplevel, "iconify"))
        self.enterContext(patch.object(tk.Text, "focus_force"))
        self.enterContext(patch.object(tk.Toplevel, "clipboard_clear"))
        self.copy = self.enterContext(patch.object(tk.Toplevel, "clipboard_append"))
        self.launch = self.enterContext(patch.object(feedback.os, "startfile"))
        self.prompts = self.enterContext(patch.object(feedback, "messagebox"))
        self.enterContext(patch.object(feedback, "FEEDBACK_EMAIL", "draft@example.invalid"))

    def dialog(self):
        self.host.open_feedback()
        return self.host.feedback

    def test_reopening_reuses_only_an_unclosed_draft(self):
        dialog = self.dialog()
        dialog.body.insert("1.0", "Keep my draft")
        self.assertIs(self.dialog(), dialog)
        self.assertEqual(dialog.text(), "Keep my draft")
        dialog.close()
        self.assertEqual(self.dialog().body.get("1.0", "end-1c"), "")
        self.launch.assert_not_called()
        self.copy.assert_not_called()

    @patch.object(language, "_current", "ja")
    def test_switching_destination_keeps_the_draft_and_reserves_the_long_warning(self):
        dialog = self.dialog()
        dialog.body.insert("1.0", "Keep my selection")
        dialog.body.tag_add("sel", "1.5", "1.7")
        self.root.update_idletasks()
        height = dialog.win.winfo_reqheight()
        original = dialog.notice["text"]
        dialog.mode._select(1)
        self.root.update_idletasks()
        self.assertNotEqual(dialog.notice["text"], original)
        self.assertEqual(dialog.win.winfo_reqheight(), height)
        self.assertEqual(dialog.body.get("sel.first", "sel.last"), "my")
        self.assertEqual(dialog.text(), "Keep my selection")
        self.launch.assert_not_called()
        self.copy.assert_not_called()

    def test_email_does_not_add_user_input_to_headers(self):
        dialog = self.dialog()
        text = "意见 &bcc=x@example.invalid? # %\none + two"
        dialog.body.insert("1.0", text)
        dialog.action.invoke()
        target = urlsplit(self.launch.call_args.args[0])
        self.assertEqual((target.scheme, target.path), ("mailto", "draft@example.invalid"))
        self.assertEqual(set(parse_qs(target.query)), {"subject", "body"})
        self.assertEqual(parse_qs(target.query)["body"], [text.replace("\n", "\r\n")])
        self.copy.assert_not_called()

    def test_github_preview_has_fixed_destination_and_no_context(self):
        dialog = self.dialog()
        text = "Double click\n译文 & label=bug #1"
        dialog.body.insert("1.0", text)
        dialog.mode._select(1)
        self.launch.assert_not_called()
        dialog.action.invoke()
        url, query = self.launch.call_args.args[0].split("?", 1)
        self.assertEqual(url, "https://github.com/Gary-KU/Inkwing/issues/new")
        self.assertEqual(parse_qs(query), {"title": ["Double click"], "body": [text]})
        self.copy.assert_not_called()

    @patch.object(feedback, "FEEDBACK_EMAIL", "")
    def test_no_address_and_long_feedback_require_copy_consent(self):
        dialog = self.dialog()
        self.assertFalse(hasattr(dialog, "mode"))
        text = "反馈" * 250
        dialog.body.insert("1.0", text)
        self.prompts.askokcancel.return_value = False
        dialog.preview()
        self.copy.assert_not_called()
        self.launch.assert_not_called()
        self.prompts.askokcancel.return_value = True
        dialog.preview()
        self.copy.assert_called_once_with(text)
        self.launch.assert_called_once_with(feedback.ISSUES)

    def test_blank_or_missing_handler_never_claims_submission(self):
        dialog = self.dialog()
        dialog.body.insert("1.0", "  \t")
        dialog.preview()
        self.launch.assert_not_called()
        self.launch.side_effect = OSError
        dialog.body.insert("1.0", "Keep me")
        dialog.preview()
        self.prompts.showwarning.assert_called_once()
        self.copy.assert_not_called()
        self.assertEqual(dialog.text(), "Keep me")
        dialog.win.iconify.assert_not_called()
