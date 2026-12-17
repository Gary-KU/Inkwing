"""Menu text contracts, compact rendering, and navigation without opening a window."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

from PIL import ImageDraw

from crow_overlay_app.config import language, settings
from crow_overlay_app.ui.core import menu, menu_art, preferences, theme
from crow_overlay_app.ui.companion import orb
from crow_overlay_app.ui.core.drawing import AA


class MenuTests(TestCase):
    def setUp(self):
        self.enterContext(patch.object(language, "_current", "en"))
        self.t = theme.tokens(theme.THEMES[0])

    def test_static_keys_are_formatted_once_and_literals_are_opaque(self):
        rows = [
            dict(label="新版 v{0}", label_args=("2.1",), detail="跟随系统", detail_literal=True),
            dict(label="界面语言", literal=True, detail="新版 v{0}", detail_args=("2.2",)),
            dict(label=theme.THEMES[2], icon="swatch"),
        ]
        with patch.object(menu_art, "ui", wraps=language.ui) as translate:
            menu_art.render(rows, self.t.name)
        self.assertEqual(
            translate.call_args_list,
            [call("新版 v{0}", "2.1"), call("新版 v{0}", "2.2"), call(theme.THEMES[2])],
        )
        _, _, layout = menu_art._layout(rows, self.t, AA)
        self.assertEqual((layout[0].label, layout[0].detail), ("New v2.1", "跟随系统"))
        self.assertEqual((layout[1].label, layout[1].detail), ("界面语言", "New v2.2"))
        self.assertEqual(layout[2].swatch, theme.tokens(theme.THEMES[2]).swatch)
        self.assertEqual(layout[2].label, language.ui(theme.THEMES[2]))

    def test_only_explicit_icons_are_drawn_even_for_history_and_arrows(self):
        rows = [
            dict(label="最近翻译"),
            dict(label="中英互译 →"),
            dict(label=theme.THEMES[0]),
            dict(label="原位替换", literal=True, icon="history"),
        ]
        with patch.object(menu_art, "draw_icon", wraps=menu_art.draw_icon) as icons:
            menu_art.render(rows, self.t.name)
        self.assertEqual([item.args[1] for item in icons.call_args_list], ["history"])

    def test_preferences_keep_native_names_and_localize_system(self):
        with patch.object(settings, "read_flag", return_value=False):
            self.assertEqual(preferences.sound_row(None)["label"], "完成提示音")
        for code in language.CHOICES:
            with self.subTest(code=code), patch.object(language, "preference", return_value=code):
                row = preferences.language_row(None)
                self.assertEqual(row["label"], "界面语言")
                self.assertEqual(row["detail_literal"], code != "system")
                _, _, layout = menu_art._layout([row, *row["children"]()], self.t, AA)
                self.assertEqual(layout[0].detail, language.NAMES.get(code, "System"))
                self.assertEqual(layout[1].label, "System")
                self.assertEqual([r.label for r in layout[2:]], list(language.NAMES.values()))

    def test_compact_text_and_hit_boxes_fit_all_locales_at_high_dpi(self):
        rows = [
            dict(
                label="软件更新", icon="refresh", detail="新版 v{0}",
                detail_args=("1.3.7",), kind="cascade",
            ),
            dict(label="悬浮球音效", icon="voice", kind="check", selected=True),
            dict(kind="separator"),
            dict(label="隐藏悬浮球", icon="quit", kind="danger"),
        ]
        normal, _ = menu_art.render(rows, self.t.name)
        self.assertGreaterEqual(normal.width, self.t.size.menu_width)
        for code in language.NAMES:
            for scale in (1, 1.25, 2):
                with self.subTest(code=code, scale=scale), patch.object(language, "_current", code):
                    with patch.object(ImageDraw.ImageDraw, "text", autospec=True) as text:
                        image, hits = menu_art.render(rows, self.t.name, scale=scale, compact=True)
                    if code in ("zh", "zh-Hant"):
                        self.assertTrue(158 <= image.width / scale <= 180)
                    self.assertIsNone(hits[2])
                    self.assertEqual(image.getpixel((0, 0))[3], 0)
                    self.assertAlmostEqual(hits[0][3] - hits[0][1], 31 * scale, delta=1)
                    bounds = []
                    for item in text.call_args_list:
                        _, (x, y), value = item.args
                        left, top, right, bottom = item.kwargs["font"].getbbox(value)
                        bounds.append(
                            tuple(n / AA for n in (x + left, y + top, x + right, y + bottom))
                        )
                    self.assertEqual(len(bounds), 4)
                    self.assertLess(bounds[0][2], bounds[1][0])
                    for index, (left, top, right, bottom) in zip((0, 0, 1, 3), bounds):
                        x1, y1, x2, y2 = hits[index]
                        self.assertTrue(x1 < left < right < x2 and y1 < top < bottom < y2)

    def test_back_rows_keep_parent_translation_and_selection_through_nesting(self):
        popup = menu.Menu(Mock())
        popup.title = ""
        popup.rows = [
            dict(
                label="新版 v{0}",
                label_args=("3.0",),
                children=lambda: [dict(label="外观", literal=True, children=list)],
            )
        ]

        def page(rows, title="", hover=-1):
            popup.rows, popup.title, popup.hover = rows, title, hover

        popup.page = page
        popup.invoke(0)
        self.assertEqual(menu_art._layout(popup.rows, self.t, AA)[2][0].label, "New v3.0")
        popup.invoke(2)
        self.assertEqual(popup.rows[0]["icon"], "prev")
        self.assertEqual(menu_art._layout(popup.rows, self.t, AA)[2][0].label, "外观")
        popup.invoke(0)
        self.assertEqual(popup.hover, 2)
        popup.back()
        self.assertEqual(popup.hover, 0)
        self.assertFalse(popup.stack)

    def test_compact_submenu_refits_and_tracks_badge_at_screen_edge(self):
        owner = SimpleNamespace(root=Mock(), x=920, y=700, side=56, scale=1)
        popup = orb.OrbMenu(owner)
        self.assertTrue(popup.compact)
        self.assertFalse(menu.Menu.compact)
        popup.theme = self.t.name
        popup.area, popup.margin, popup.base_scale = (0, 0, 1000, 768), 8, 1
        popup.win, popup.view = Mock(), Mock()
        self.enterContext(patch.object(menu.win32, "get_hwnd", return_value=1))
        self.enterContext(patch.object(menu.win32, "set_capture"))
        place = self.enterContext(patch.object(menu.win32, "place"))
        self.enterContext(
            patch.object(
                menu.ImageTk,
                "PhotoImage",
                side_effect=lambda image, master: SimpleNamespace(
                    width=lambda: image.width, height=lambda: image.height
                ),
            )
        )
        popup.page([dict(label="切换角色", detail="墨翎小乌鸦", kind="cascade", icon="spark")])
        first = place.call_args.args
        popup.page([dict(label="切换角色", kind="back", icon="prev"), dict(label="奶蛙")])
        second = place.call_args.args
        self.assertGreater(first[3], second[3])
        for _, x, y, width, height in (first, second):
            self.assertEqual(x + width, owner.x - 8)
            self.assertLessEqual(y + height, 760)
            self.assertGreater(y + height, owner.y)
