"""Check focus materials and native title-bar requests without capturing the desktop."""

import unittest
from unittest.mock import Mock, patch

from crow_overlay_app.platform import win32
from crow_overlay_app.ui.core import appearance
from crow_overlay_app.ui.reader import hud, inline
from crow_overlay_app.ui.core.theme import THEMES, tokens
from PIL import Image, ImageDraw


class MaterialTests(unittest.TestCase):
    def test_hud_uses_drawn_slots_at_each_scale(self):
        for name in THEMES:
            theme = tokens(name)
            for scale in (1.0, 1.25, 1.5, 2.0):
                row = hud.hud_layout("本地提示 · AI 解读中", theme, scale)
                image = hud.hud_image(row, theme, "open")
                self.assertEqual(row.size, image.size)
                self.assertEqual(row.hit(-1, 0), "")
                for action in ("open", "close", "status"):
                    self.assertEqual(row.hit(*row.rect(action).center), action)

    def test_inline_material_respects_height_contrast_and_opacity(self):
        for value in (20, 230):
            base = Image.new("L", (480, 80), value)
            boxes = {1: (5, 10, 120, 28), 2: (5, 36, 120, 54)}
            layer, count = inline.render(base, boxes, {1: "注释一", 2: "注释二"}, "// ", 0.8)
            self.assertEqual(count, 2)
            self.assertLessEqual(layer.getchannel("A").getextrema()[1], 204)
            self.assertGreater(layer.getbbox()[0], 120)
            self.assertIsNone(layer.crop((0, 31, 480, 33)).getbbox())
            ImageDraw.Draw(base).rectangle((166, 8, 178, 10), fill=255 - value)
            self.assertEqual(inline.render(base, boxes, {1: "不能遮挡"}, "// ", 1)[1], 0)

    def test_backdrop_and_corner_attributes(self):
        for transient, kind in (
            (False, win32.DWMSBT_MAINWINDOW),
            (True, win32.DWMSBT_TRANSIENTWINDOW),
        ):
            with (
                patch.object(win32, "get_hwnd", return_value=101),
                patch.object(win32, "_attribute") as attr,
            ):
                win32.titlebar(Mock(), True, "#203040", transient=transient)
            attr.assert_any_call(101, win32.DWMWA_WINDOW_CORNER_PREFERENCE, win32.DWMWCP_ROUND)
            attr.assert_any_call(101, win32.DWMWA_SYSTEMBACKDROP_TYPE, kind)
            attr.assert_any_call(101, win32.DWMWA_CAPTION_COLOR, 0x403020)

    def test_theme_watch_reads_only_on_change(self):
        root, notify = Mock(), Mock()
        with (
            patch.object(appearance.ThemeWatch, "_arm"),
            patch.object(appearance, "theme_name", side_effect=[THEMES[0], THEMES[2]]) as read,
            patch.object(win32, "signalled", side_effect=[False, True]),
            patch.object(win32, "close_handle") as release,
        ):
            watcher = appearance.watch_theme(root, notify, THEMES[0])
            watcher.event = 7
            watcher._tick()
            self.assertEqual(read.call_count, 1)
            watcher._tick()
            notify.assert_called_once_with(THEMES[2])
            watcher.close()
            release.assert_called_once_with(7)
