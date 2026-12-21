"""Settings dialog checks without touching a real credential, model or endpoint."""

import gc
import threading
import tkinter as tk
from queue import SimpleQueue
from tkinter import ttk
from unittest import TestCase
from unittest.mock import Mock, patch

from inkwing.config import language
from inkwing.translate import custom
from inkwing.ui.core.drawing import AA
from inkwing.ui.dialogs import translator
from inkwing.ui.core.theme import THEMES, font, px


class TranslatorUITests(TestCase):
    @classmethod
    def tearDownClass(cls):
        gc.collect()

    def setUp(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        ttk.Style(root).theme_use("clam")
        self.root = root
        self.service = None
        self.apply = Mock()
        self.closed = Mock()
        self.vault = self.enterContext(patch.object(translator, "saved"))
        self.vault.load.return_value = None
        self.save = self.enterContext(patch.object(translator.tr, "save_engine"))
        self.enterContext(
            patch.object(translator.tr, "load_engine", return_value=translator.tr.AUTO)
        )
        self.enterContext(patch.object(tk.Toplevel, "focus_force"))
        self.enterContext(patch.object(tk.Toplevel, "deiconify"))

    def dialog(self):
        ui = translator.TranslatorSettings(
            self.root, THEMES[1], service=self.service, persist=True, selected=False,
            current_engine=lambda: translator.tr.AUTO, on_apply=self.apply, on_close=self.closed,
        )
        self.addCleanup(ui.close)
        self.assertEqual(ui.win.winfo_class(), "InkwingTranslatorSettings")
        return ui

    def test_key_is_not_reused_after_changing_destination(self):
        self.service = self.vault.load.return_value = custom.service(
            custom.OPENAI, "https://example.com/v1", "example", "local-test"
        )
        ui = self.dialog()
        self.assertTrue(ui.remember.get())
        self.assertEqual(ui.key.get(), "local-test")
        ui.url.set("https://example.org/v1")
        self.assertFalse(ui.key.get())
        self.assertEqual(ui.profile().key, "")
        ui.provider._select(2)
        self.assertFalse(ui.key.get())
        self.assertEqual(ui.profile().kind, custom.LIBRE)
        ui.close()
        ui.close()
        self.closed.assert_called_once_with()
        self.vault.remember.assert_not_called()
        self.save.assert_not_called()

    def test_model_field_has_a_themeable_dark_background_in_native_ttk(self):
        style = ttk.Style(self.root)
        if "vista" not in style.theme_names():
            self.skipTest("Windows native ttk theme required")
        style.theme_use("vista")
        ui = self.dialog()
        self.assertIn("Inkwing.Model.field", style.element_names())
        self.assertEqual(style.lookup("Model.TCombobox", "fieldbackground"),
                         ui.theme.paper)

    def test_provider_tabs_fit_the_five_locales(self):
        ui = self.dialog()
        unit = ui.provider.scale * AA
        face = font(px(10, unit), True)
        for language_tag in language.NAMES:
            with patch.object(language, "_current", language_tag):
                for field, (left, _, right, _) in zip(ui.provider.values, ui.provider.boxes, strict=True):
                    with self.subTest(locale=language_tag, provider=field):
                        self.assertLessEqual(face.getlength(language.ui(field)), right - left - 8 * unit)

    def test_official_provider_requires_only_app_id_and_secret(self):
        ui = self.dialog()
        for provider in (custom.BAIDU, custom.YOUDAO):
            ui.provider._select(custom.KINDS.index(provider))
            self.assertFalse(ui.url_row.winfo_manager())
            self.assertFalse(ui.model_row.winfo_manager())
            self.assertTrue(ui.app_id_row.winfo_manager())
            ui.app_id.set("app-01")
            ui.key.set("provider-secret")
            self.assertEqual(ui.profile().url, custom.SIGNED_ENDPOINTS[provider])
        ui.accept()
        applied = self.apply.call_args.args[0]
        self.assertEqual((applied.kind, applied.app_id), (custom.YOUDAO, "app-01"))
        self.vault.select.assert_called_once_with(applied, False)

    def test_ollama_download_requires_confirmation_and_is_not_saved(self):
        ui = self.dialog()
        self.assertFalse(ui.remember.get())
        with (
            patch.object(translator.messagebox, "askokcancel", return_value=False) as prompt,
            patch.object(translator.deployment, "pull") as download,
        ):
            ui.start("download")
            prompt.assert_called_once()
            download.assert_not_called()
        self.assertIsNone(ui.timer)
        self.vault.remember.assert_not_called()
        self.save.assert_not_called()

    def test_trial_never_applies_or_uses_selection(self):
        ui = self.dialog()
        results = SimpleQueue()
        with patch.object(custom, "translate", return_value="文件已就绪。") as call:
            translator._run("test", ui.profile(), results, threading.Event())
        self.assertEqual(call.call_args.args[1:4], ("The file is ready.", "en", "zh-CN"))
        self.assertIn("文件已就绪。", results.get_nowait()[1])
        self.apply.assert_not_called()
        self.vault.remember.assert_not_called()
        self.save.assert_not_called()

    def test_changing_profile_invalidates_queued_trial(self):
        ui = self.dialog()
        with patch.object(translator.threading, "Thread"):
            ui.start("test")
        cancel = ui.cancel
        ui.results.put(("test", "old trial"))
        ui.provider._select(1)
        self.assertTrue(cancel.is_set())
        self.assertIsNone(ui.timer)
        self.assertIsNone(ui.results)
        self.assertNotIn("old trial", ui.message.cget("text"))
        self.save.assert_not_called()
