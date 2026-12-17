"""Offline checks for theme migration, DPI and grouped model controls."""

import gc
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from crow_overlay_app.code_reader import profiles
from crow_overlay_app.config import providers, settings
from crow_overlay_app.ui.core import drawing, theme
from crow_overlay_app.ui.core.controls import Segmented, retint, surface
from crow_overlay_app.ui.reader.settings import ReaderSettings
from PIL import Image, ImageDraw


class ThemeTests(TestCase):
    def test_dpi_and_palette_compatibility(self):
        for dpi in (96, 120, 144, 192):
            scale = theme.dpi_scale(SimpleNamespace(winfo_fpixels=lambda _: dpi))
            self.assertEqual(theme.px(96, scale), dpi)
            self.assertEqual(theme.tk_font(16, scale=scale)[1], -round(16 * dpi / 96))
        for name in theme.THEMES:
            t = theme.tokens(name)
            palette = theme.palette(name)
            self.assertEqual(palette["tile"], t.well)
            self.assertEqual(t.well, t.well_on(t.bg))
            self.assertNotEqual(t.well, t.slider)
            self.assertNotEqual(t.well, t.bg)
            self.assertEqual(t.radius, theme.tokens(theme.THEMES[0]).radius)

    def test_segmented_pixel_edges_have_no_gaps_after_scaling(self):
        for scale in (1, 1.25, 1.5):
            unit = drawing.AA * scale
            width, height = round(473 * unit), round(32 * unit)
            t = theme.tokens(theme.THEMES[0])
            image = Image.new("RGB", (width, height), t.bg)
            boxes = drawing.draw_segmented(
                ImageDraw.Draw(image), (0, 0, width, height), 5, 3, t, scale=unit
            )
            self.assertEqual((boxes[0][0], boxes[-1][2]), (0, width))
            self.assertEqual([box[0] for box in boxes[1:]], [box[2] for box in boxes[:-1]])
            self.assertEqual(image.getpixel((width * 7 // 10, height // 2)), (255, 255, 255))


class ComponentTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        # Release any Tk / callback cycles on their owning thread before worker tests.
        gc.collect()

    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        ttk.Style(self.root).theme_use("clam")
        self.theme = theme.tokens(theme.THEMES[0])
        self.root.configure(bg=self.theme.bg)

    def test_segmented_navigation_callback_and_recolor(self):
        changes = []
        tabs = Segmented(
            self.root, ("源代码", "中文注释"), "源代码", changes.append, self.theme, width=211
        )
        self.assertEqual(tabs._hit(0), 0)
        self.assertEqual(tabs._hit(tabs.width - 1), 1)
        self.assertEqual(tabs._hit(tabs.width), -1)
        tabs._move(-1)
        self.assertEqual(tabs.get(), "中文注释")
        self.assertEqual(changes, ["中文注释"])
        tabs.configure(state="disabled")
        tabs._move(1)
        self.assertEqual(tabs.current(), 1)
        tabs.set_theme(theme.THEMES[1])
        tabs.set_values(("低", "中", "高"), "中")
        self.assertTrue(tabs.theme.dark)
        self.assertEqual(tabs.get(), "中")
        self.assertEqual(changes, ["中文注释"])

    def test_surface_retint_keeps_child_widgets(self):
        frame = surface(self.root, self.theme.paper)
        editor = tk.Entry(frame)
        editor.insert(0, "in progress")
        dark = theme.tokens(theme.THEMES[1])
        retint(frame, dark.paper, dark.line, dark.specular)
        self.assertEqual(frame["bg"], dark.paper)
        self.assertEqual(editor.get(), "in progress")

    @patch.object(settings, "winreg")
    @patch.object(profiles, "vault")
    @patch("crow_overlay_app.ui.reader.settings.win32.titlebar")
    def test_grouped_settings_reset_key_on_provider_change(self, titlebar, vault, registry):
        registry.QueryValueEx.side_effect = FileNotFoundError
        vault.read_key.return_value = "dummy"
        reader = SimpleNamespace(
            root=self.root,
            theme=theme.THEMES[0],
            service=None,
            model_name=providers.CODEX_MODELS[0],
            effort="low",
        )
        dialog = ReaderSettings(reader)
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.win.winfo_class(), "InkwingReaderSettings")
        self.assertEqual(dialog.provider.values, tuple(providers.PRESETS))
        self.assertEqual(dialog.strength.get(), "低")
        dialog.provider._select(1)
        self.assertEqual(dialog.name, providers.DEEPSEEK)
        self.assertEqual(dialog.key.get(), "dummy")
        self.assertTrue(dialog.key_entry["show"])
        dialog.choose(providers.CUSTOM)
        self.assertEqual(dialog.key.get(), "")
        self.assertEqual(dialog.strength.get(), "跟随服务")
        self.assertFalse(dialog.key_link.winfo_manager())
        self.assertIsNone(dialog.win.grab_current())
        registry.SetValueEx.assert_not_called()
        vault.save_key.assert_not_called()
