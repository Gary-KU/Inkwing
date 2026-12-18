"""Measure hidden provider forms with synthetic work areas, models and credentials."""

import gc
import tkinter as tk
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from crow_overlay_app.code_reader import profiles
from crow_overlay_app.config import language, providers, settings
from crow_overlay_app.platform import win32
from crow_overlay_app.translate import custom
from crow_overlay_app.ui.core import controls, theme
from crow_overlay_app.ui.dialogs import translator
from crow_overlay_app.ui.reader import settings as reader


class SettingsSizeTests(TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(gc.collect)
        self.addCleanup(self.root.destroy)
        self.enterContext(patch.object(tk.Toplevel, "deiconify"))
        self.enterContext(patch.object(tk.Toplevel, "focus_force"))
        self.enterContext(patch.object(win32, "titlebar"))
        self.enterContext(patch.object(settings, "read_object", return_value={}))
        self.enterContext(patch.object(profiles, "remembered_key", return_value=""))
        self.enterContext(patch.object(translator.saved, "load", side_effect=AssertionError))
        self.area = self.enterContext(patch.object(win32, "work_area"))

    def forms(self, scale):
        stub = SimpleNamespace(
            root=self.root, theme=theme.THEMES[0], service=None,
            model_name=providers.CODEX_MODELS[0], effort="low",
        )
        with (
            patch.object(controls, "dpi_scale", return_value=scale),
            patch.object(reader, "dpi_scale", return_value=scale),
            patch.object(translator, "dpi_scale", return_value=scale),
        ):
            models = reader.ReaderSettings(stub)
            engines = translator.TranslatorSettings(
                self.root, stub.theme, service=None, persist=False, selected=True,
                current_engine=Mock(), on_apply=Mock(), on_close=Mock(),
            )
        return models, engines

    def check_bounds(self, dialog, area):
        left, top, right, bottom = area
        dialog.win.update_idletasks()
        x, y = dialog._origin
        self.assertGreaterEqual(x, left)
        self.assertGreaterEqual(y, top)
        self.assertLessEqual(x + dialog.win.winfo_reqwidth() + dialog.px(16), right)
        self.assertLessEqual(y + dialog.win.winfo_reqheight() + dialog.px(40), bottom)
        self.assertTrue(dialog.apply.winfo_manager())
        rows = [row for row in dialog.rows if row.winfo_manager()]
        self.assertGreaterEqual(rows[-1].winfo_reqheight(), dialog.apply.winfo_reqheight())

    def test_short_monitor_and_high_dpi_across_providers(self):
        for scale, area, locale in (
            (1.5, (-1366, 30, 0, 725), "zh"),
            (2, (0, 0, 1920, 984), "ja"),
            (2, (0, 0, 1280, 672), "en"),
        ):
            with self.subTest(scale=scale, area=area), patch.object(language, "_current", locale):
                self.area.return_value = area
                models, engines = self.forms(scale)
                for form, names in ((models, providers.PRESETS), (engines, custom.KINDS)):
                    for name in names:
                        form.choose(name)
                        self.check_bounds(form, area)
                        self.assertTrue(form.key_entry["show"])
                    form.win.destroy()

    def test_moving_between_monitors_restores_heading_and_roomier_rows(self):
        self.area.return_value = (0, 0, 1920, 1040)
        models, engines = self.forms(1.5)
        for dialog in (models, engines):
            self.assertEqual(dialog.rows[0].winfo_reqheight(), dialog.px(dialog.theme.size.form_row))
            with (
                patch.object(dialog.win, "winfo_ismapped", return_value=True),
                patch.object(win32, "window_rect", return_value=(-1210, 320, -380, 880)),
                patch.object(win32, "monitor_work_area") as work,
            ):
                for height, visible in ((630, False), (695, True)):
                    work.return_value = (-1366, 0, 0, height)
                    dialog.fit_provider(models.info if dialog is models else engines.hint)
                    self.assertEqual(bool(dialog.heading.winfo_manager()), visible)
                    self.check_bounds(dialog, work.return_value)
            dialog.win.destroy()
