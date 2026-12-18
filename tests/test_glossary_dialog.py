"""Exercise the glossary using hidden Tk windows and synthetic, in-memory data."""

import tkinter as tk
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from inkwing.config import language
from inkwing.platform import win32
from inkwing.translate import glossary
from inkwing.ui.core import controls
from inkwing.ui.core.theme import THEMES
from inkwing.ui.dialogs import glossary as dialog

PACK = glossary.Pack("software", "软件开发", (glossary.Term("Cache", "缓存", "software"),))
EXTRA = glossary.Pack("extra", "软件开发", (glossary.Term("Code", "代码", "extra"),), False)
STATE = glossary.State((PACK,), frozenset(), (glossary.Term("AI-native", "AI 原生"),))


class GlossaryDialogTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.enterContext(patch.object(win32, "titlebar"))
        self.enterContext(patch.object(dialog.GlossaryDialog, "present"))
        self.save = self.enterContext(patch.object(glossary, "save"))
        self.messages = self.enterContext(patch.object(dialog, "messagebox"))
        self.messages.askyesno.return_value = False
        self.files = self.enterContext(patch.object(dialog, "filedialog"))
        self.open = self.enterContext(patch.object(dialog.os, "startfile"))
        self.applied, self.closed = Mock(), Mock()

    def window(self, state=STATE, **draft):
        return dialog.GlossaryDialog(
            self.root, THEMES[1], state, on_apply=self.applied, on_close=self.closed, **draft
        )

    def test_prefill_and_close_never_persist_a_selection(self):
        window = self.window(source="Cache", target="缓存", keep=True)
        self.assertEqual((window.source.get(), window.mode.current()), ("Cache", 1))
        window.close()
        self.closed.assert_called_once_with()
        self.save.assert_not_called()
        self.applied.assert_not_called()
        self.open.assert_not_called()

    def test_scoped_override_survives_toggle_and_can_be_deleted(self):
        window = self.window(source="Cache", target="缓存")
        window.mode.current(1)
        window.scope.current(1)
        window._show_mode()
        window.save_term()
        term = glossary.Term("Cache", None, "software")
        self.assertEqual(window.state.personal, (term, *STATE.personal))
        self.assertNotIn(term, window.state.active())
        window.library()
        window.toggle(PACK)
        self.assertIn(term, window.state.active())
        self.assertTrue(window.switches[PACK.key].switch)
        window.edit(term, existing=True)
        window.delete_term()
        self.assertIn(term, window.state.personal)
        self.messages.askyesno.return_value = True
        window.delete_term()
        self.assertEqual(window.state.personal, STATE.personal)

    def test_case_and_dash_variant_requires_overwrite_only_within_same_scope(self):
        window = self.window(source="ai‑Native", target="新译法")
        window.save_term()
        self.save.assert_not_called()
        self.messages.askyesno.assert_called_once()
        window.scope.current(1)
        window.save_term()
        self.assertEqual(len(window.state.personal), 2)
        self.messages.askyesno.return_value = True
        window.edit(window.state.personal[0], existing=True)
        window.scope.current(0)
        window.save_term()
        self.assertEqual(window.state.personal, (glossary.Term("ai‑Native", "新译法"),))

    def test_empty_target_cannot_silently_become_keep_original(self):
        window = self.window(source="Cache")
        window.save_term()
        self.messages.showwarning.assert_called_once()
        self.save.assert_not_called()
        window.cancel()
        self.applied.assert_not_called()

    def test_failed_write_preserves_previous_snapshot_and_switch(self):
        window = self.window()
        self.save.side_effect = OSError()
        switch = window.switches[PACK.key]
        window.toggle(PACK)
        self.assertIs(window.state, STATE)
        self.applied.assert_not_called()
        self.assertFalse(switch.switch)
        self.save.side_effect = None
        window.toggle(PACK)
        self.assertTrue(switch.switch)
        self.applied.assert_called_once_with(window.state)
        self.assertEqual(window.state.enabled, {PACK.key})

    def test_confirm_import_then_protect_scoped_terms_on_removal(self):
        installed = replace(STATE, packs=(PACK, EXTRA), enabled=frozenset({EXTRA.key}))
        window = self.window()
        self.files.askopenfilename.return_value = "example.json"
        with patch.object(glossary, "import_pack", return_value=installed):
            window.import_file()
            self.save.assert_not_called()
            self.messages.askyesno.return_value = True
            window.import_file()
        self.applied.assert_called_once_with(installed)
        self.assertEqual(window.pack, EXTRA)
        window.edit(EXTRA.terms[0])
        window.save_term()
        window.inspect(EXTRA)
        window.remove_pack()
        self.messages.showwarning.assert_called_once()
        self.assertIn(EXTRA, window.state.packs)
        window.edit(window.state.personal[0], existing=True)
        window.delete_term()
        window.inspect(EXTRA)
        window.remove_pack()
        self.assertEqual(window.state, STATE)

    def test_personal_export_requires_consent_and_pack_export_excludes_dictionary(self):
        window = self.window()
        window.library(True)
        self.files.asksaveasfilename.return_value = "share.json"
        with patch.object(glossary, "export_terms") as export:
            window.export_file()
            self.files.asksaveasfilename.assert_not_called()
            export.assert_not_called()
            self.messages.askyesno.return_value = True
            window.export_file()
            export.assert_called_once_with(STATE, Path("share.json"), "")
            window.inspect(PACK)
            window.export_file()
            export.assert_called_with(STATE, Path("share.json"), PACK.key)
        self.open.assert_not_called()
        window.community()
        self.open.assert_called_once_with("https://github.com/Gary-KU/Inkwing/tree/main/packaging/glossaries")

    def test_all_languages_fit_short_display_at_double_scale(self):
        self.enterContext(patch.object(win32, "work_area", return_value=(-1280, 0, 0, 672)))
        for module in (dialog, controls):
            self.enterContext(patch.object(module, "dpi_scale", return_value=2))

        def check_size(window):
            self.root.update_idletasks()
            self.assertLessEqual(window.footer.winfo_reqwidth(), window.px(window.body_width))
            self.assertLessEqual(window.win.winfo_reqwidth(), 924)
            self.assertLessEqual(window.win.winfo_reqheight(), 576)

        for locale in language.NAMES:
            with self.subTest(locale=locale), patch.object(language, "_current", locale):
                window = self.window(replace(STATE, packs=(PACK, EXTRA)))
                check_size(window)
                window.inspect(replace(EXTRA, name="词库" * 18))
                check_size(window)
                window.library(True)
                check_size(window)
                window.edit(STATE.personal[0], existing=True)
                check_size(window)
                window.close()
