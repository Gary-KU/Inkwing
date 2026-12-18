"""Menu size, navigation and command routing with inert application boundaries."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from crow_overlay_app.config import language, settings
from crow_overlay_app.ui.core import menu, menu_art, theme
from crow_overlay_app.ui.core.drawing import AA
from crow_overlay_app.ui.dialogs import updater
from crow_overlay_app.ui.overlay import actions
from crow_overlay_app.ui.reader.actions import ReaderActions
from tests.overlay_fixture import build_overlay


def entry(rows, label):
    return next(row for row in rows if row.get("label") == label)


class MenuDensityTests(TestCase):
    def setUp(self):
        self.app = build_overlay()
        self.app.code_ready = True
        self.app.session.phase = "run"
        self.app.session.answer = "Result"
        self.app.surface.capture_enabled = True
        self.app.toolbar.immersive = True
        self.app.workers.service = SimpleNamespace(kind="LibreTranslate")
        self.t = self.app.palette = theme.tokens(theme.THEMES[1])
        self.enterContext(patch.object(language, "_current", "zh"))
        self.enterContext(patch.object(language, "preference", return_value="zh"))
        self.enterContext(patch.object(updater.jobs, "available", return_value=None))
        self.enterContext(patch.object(updater.jobs, "enabled", return_value=True))
        self.enterContext(patch.object(settings, "read_flag", return_value=False))
        self.enterContext(patch.object(actions.offline, "installed", return_value=True))
        self.enterContext(patch.object(actions.tr, "early_fallback_enabled", return_value=True))

    def test_result_actions_stay_accessible_and_idle_has_no_dead_commands(self):
        app = self.app
        app.begin = Mock()
        app.open_code = Mock()
        rows = app.menus.menu_rows()
        entry(rows, "复制译文")["command"]()
        app.card.copy_text.assert_called_once_with("Result")
        start = entry(rows, "翻译与解读")["children"]()
        entry(start, "实时翻译")["command"]()
        app.begin.assert_called_once_with(True)
        entry(start, "代码解读")["command"]()
        app.open_code.assert_called_once()
        entry(rows, "最近翻译")["command"]()
        app.card.recent.assert_called_once()
        updates = entry(rows, "更新与反馈")["children"]()
        entry(updates, "检查更新…")["command"]()
        app.host.updates.open.assert_called_once()
        display = entry(rows, "显示与交互")["children"]()
        self.assertTrue(entry(display, "原位无感模式")["selected"])
        self.assertTrue(entry(display, "截图时保留翻译")["selected"])
        self.assertEqual(len(entry(display, "框选后滚动")["children"]()), 3)
        self.assertFalse(entry(display, "固定位置")["selected"])
        prefs = entry(rows, "偏好设置")["children"]()
        self.assertTrue(entry(prefs, self.t.name)["selected"])
        self.assertEqual(len(entry(prefs, "界面语言")["children"]()), 6)
        self.assertIn("command", entry(prefs, "完成提示音"))
        app.session.phase = "idle"
        app.code_ready = False
        idle = app.menus.menu_rows()
        self.assertFalse({"结束本次", "复制译文", "代码解读"} & {r.get("label") for r in idle})
        self.assertEqual(entry(idle, "单次翻译")["shortcut"], "Alt + X")

    def test_all_locales_and_scales_bound_the_root_and_every_submenu(self):
        def visit(rows):
            yield rows
            for row in rows:
                if "children" in row:
                    back = dict(kind="back", icon="prev", label=row["label"])
                    yield from visit([back, dict(kind="separator"), *row["children"]()])

        for code in language.NAMES:
            with patch.object(language, "_current", code):
                for phase in ("idle", "run"):
                    self.app.session.phase = phase
                    root = self.app.menus.menu_rows()
                    self.assertLessEqual(sum(r.get("kind") != "separator" for r in root), 10)
                    for rows in visit(root):
                        for scale in (1, 1.25, 1.5, 2):
                            w, h, layout = menu_art._layout(rows, self.t, scale * AA)
                            self.assertLessEqual(w, self.t.size.menu_max_width)
                            self.assertLessEqual(h, 384)
                            for item in layout:
                                if item.kind != "separator":
                                    self.assertGreaterEqual(item.bottom - item.top, 30)
                                self.assertNotIn("…", item.label[:-1])
                            if rows is root and code == "zh":
                                self.assertLessEqual(w, 212)
                                self.assertLessEqual(h, 336)

    def test_reader_abbreviates_only_the_displayed_model_id(self):
        window = Mock(model_name="model-" + "very-long-" * 500 + "-v2", settings=None)
        window.controller.available_models.return_value = [window.model_name]
        reader = ReaderActions(window)
        reader._open_menu = Mock()
        reader.model_menu()
        rows = reader._open_menu.call_args.args[1]
        width, _, layout = menu_art._layout(rows, self.t, AA)
        self.assertLessEqual(width, self.t.size.menu_max_width)
        self.assertTrue(layout[0].label.startswith("model-") and layout[0].label.endswith("-v2"))
        self.assertIn("…", layout[0].label)
        rows[0]["command"]()
        window.controller.select_model.assert_called_once_with(window.model_name)
        reader.appearance_menu()
        rows = reader._open_menu.call_args.args[1]
        self.assertLessEqual(menu_art.render(rows, self.t.name)[0].width, 210)

    def test_long_detail_wraps_beside_switch_and_expands_its_hit_box(self):
        rows = [dict(kind="check", icon="eye", label="Minimal overlay",
                     detail="Hide toolbar when not in use", literal=True, detail_literal=True),
                dict(label="外观")]
        for scale in (1, 1.25, 2):
            im, hits = menu_art.render(rows, self.t.name, scale=scale, max_width=240)
            self.assertLessEqual(im.width, 240 * scale)
            self.assertGreater(hits[0][3] - hits[0][1], 42 * scale)
            self.assertEqual(hits[1][1], hits[0][3])
            self.assertLess(hits[-1][3], im.height)

    def test_small_monitor_navigation_retains_scale_and_restores_parent_page(self):
        popup = menu.Menu(Mock())
        popup.theme, popup.base_scale = self.t.name, 2
        popup.win, popup.view = Mock(), Mock()
        popup.area, popup.margin, popup.anchor = (-1100, 0, 0, 640), 16, (-12, 632)
        self.enterContext(patch.object(menu.win32, "get_hwnd", return_value=1))
        self.enterContext(patch.object(menu.win32, "set_capture"))
        place = self.enterContext(patch.object(menu.win32, "place"))
        self.enterContext(patch.object(
            menu.ImageTk, "PhotoImage",
            side_effect=lambda image, master: SimpleNamespace(
                width=lambda: image.width, height=lambda: image.height
            ),
        ))
        rows = [dict(label=f"item {i}", literal=True, kind="cascade", children=list)
                for i in range(18)]
        popup.page(rows)
        popup.key(SimpleNamespace(keysym="Next"))
        popup.wheel(SimpleNamespace(delta=120))
        self.assertIs(popup.rows[0], rows[0])
        seen = []
        while True:
            seen.extend(row["label"] for row in popup.rows if "children" in row)
            if popup.rows[-1].get("step") != 1:
                break
            popup.invoke(len(popup.rows) - 1)
        self.assertEqual(seen, [row["label"] for row in rows])
        popup.invoke(len(popup.rows) - 1)
        self.assertEqual(popup.rows[0]["kind"], "back")
        self.assertEqual(place.call_args.args[2] + place.call_args.args[4], 632 - 16)
        popup.back()
        self.assertIs(popup.rows[popup.hover], rows[-1])
        self.assertEqual(popup.scale, 2)
        for call in place.call_args_list:
            _, x, y, w, h = call.args
            self.assertTrue(-1084 <= x and x + w <= -16)
            self.assertTrue(16 <= y and y + h <= 624)
            self.assertLessEqual(h, 490)
