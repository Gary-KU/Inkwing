"""Settings dialog checks without touching a real credential, model or endpoint."""

import gc
import threading
import tkinter as tk
from queue import SimpleQueue
from tkinter import ttk
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from crow_overlay_app.translate import custom
from crow_overlay_app.ui import translator
from crow_overlay_app.ui.theme import THEMES


class TranslatorUITests(TestCase):
    @classmethod
    def tearDownClass(cls):
        gc.collect()

    def setUp(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        ttk.Style(root).theme_use("clam")
        self.app = SimpleNamespace(
            root=root,
            policy=SimpleNamespace(persist=True),
            appearance=THEMES[1],
            workers=SimpleNamespace(service=None),
            session=SimpleNamespace(region=None, engine=translator.tr.AUTO),
            activate_engine=Mock(),
        )
        self.vault = self.enterContext(patch.object(translator, "saved"))
        self.vault.load.return_value = None
        self.save = self.enterContext(patch.object(translator.tr, "save_engine"))
        self.enterContext(
            patch.object(translator.tr, "load_engine", return_value=translator.tr.AUTO)
        )
        self.enterContext(patch.object(tk.Toplevel, "focus_force"))
        self.enterContext(patch.object(tk.Toplevel, "deiconify"))

    def dialog(self):
        ui = translator.TranslatorSettings(self.app)
        self.addCleanup(ui.close)
        self.assertEqual(ui.win.winfo_class(), "InkwingTranslatorSettings")
        return ui

    def test_key_is_not_reused_after_changing_destination(self):
        self.app.workers.service = self.vault.load.return_value = custom.service(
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
        self.vault.remember.assert_not_called()
        self.save.assert_not_called()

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
        self.app.activate_engine.assert_not_called()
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
