"""Menu size, navigation and command routing with inert application boundaries."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from inkwing.config import language, settings
from inkwing.ui.core import menu, menu_art, theme
from inkwing.ui.core.drawing import AA
from inkwing.ui.dialogs import updater
from inkwing.ui.overlay import actions
from inkwing.ui.reader.actions import ReaderActions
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
        stages = entry(display, "框选后滚动")["children"]()
        self.assertEqual([row["label"] for row in stages], ["出结果前", "出结果后"])
        self.assertTrue(all(len(stage["children"]()) == 3 for stage in stages))
        self.assertFalse(entry(display, "固定位置")["selected"])
        prefs = entry(rows, "偏好设置")["children"]()
        appearance = entry(prefs, "外观")["children"]()
        self.assertTrue(entry(appearance, self.t.name)["selected"])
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

    def test_engine_capabilities_stay_beside_the_names_in_every_locale(self):
        app = self.app
        app.change_engine = Mock()
        rows = app.menus.engine_rows()
        radios = [row for row in rows if row.get("kind") == "radio"]
        self.assertEqual(entry(radios, "仅本机翻译（中英）")["detail"], "基础 · 长文较弱")
        self.assertEqual(entry(radios, "MyMemory")["detail"], "在线备用 · 长文较弱")
        self.assertEqual(entry(radios, "Mozhi")["detail"], "Google 中转")
        self.assertNotIn("Mozhi · Google", {row["label"] for row in radios})
        self.assertEqual(entry(radios, "LibreTranslate")["detail"], "取决于模型")
        ordered = (actions.tr.AUTO, actions.tr.GOOGLE, actions.tr.MOZHI, actions.tr.MEMORY,
                   actions.tr.OFFLINE_PACK, actions.tr.OCR_ONLY, actions.tr.CUSTOM)
        for row, engine in zip(radios, ordered, strict=True):
            row["command"]()
            app.change_engine.assert_called_with(engine)
        for code in language.NAMES:
            with patch.object(language, "_current", code):
                _, _, fitted = menu_art._layout(radios, self.t, 1.5 * AA)
                for row, drawn in zip(radios, fitted, strict=True):
                    self.assertEqual(drawn.label, language.ui(row["label"]))
                    self.assertEqual(drawn.detail, language.ui(row["detail"]))
                    self.assertFalse(drawn.stacked)
        with patch.object(actions.offline, "installed", return_value=False):
            offline_row = entry(app.menus.engine_rows(), "仅本机翻译（中英）")
            self.assertEqual(offline_row["detail"], "未安装")
            self.assertTrue(offline_row["disabled"])

    def test_engine_menu_names_the_sources_of_the_current_automatic_result(self):
        app = self.app
        app.session.engine = actions.tr.AUTO
        app.session.providers = (actions.tr.MOZHI, actions.tr.MEMORY)
        entry_point = entry(app.menus.menu_rows(), "翻译引擎")
        self.assertEqual(entry_point["detail"], "Mozhi +1")
        automatic = entry(entry_point["children"](), "自动切换")
        self.assertTrue(automatic["selected"])
        self.assertEqual(automatic["detail"], "Mozhi · MyMemory")
        app.stop()
        self.assertEqual(app.session.providers, ())
        self.assertEqual(entry(app.menus.menu_rows(), "翻译引擎")["detail"], "自动切换")

    def test_automatic_refinement_entry_requires_a_configured_llm(self):
        app = self.app
        app.session.engine = actions.tr.AUTO
        self.assertNotIn("科技长文先快后精", {item.get("label") for item in app.menus.automatic_rows()})
        app.workers.service = actions.custom.service(actions.custom.OPENAI, "https://test.example", "mock")
        app.set_custom_refinement = Mock()
        rows = app.menus.automatic_rows()
        row = entry(rows, "科技长文先快后精")
        self.assertFalse(row["selected"])
        row["command"]()
        app.set_custom_refinement.assert_called_once_with(True)
        for code in language.NAMES:
            with patch.object(language, "_current", code), self.subTest(locale=code):
                width, height, _ = menu_art._layout(rows, self.t, 2 * AA)
                self.assertLessEqual(width, self.t.size.menu_max_width)
                self.assertLessEqual(height, 384)
        app.session.engine = actions.tr.GOOGLE
        self.assertEqual(app.menus.automatic_rows(), [])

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
