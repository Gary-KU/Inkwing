"""Exercise scroll preferences and menu commands without a desktop or real registry."""

import winreg
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from inkwing.config import language, settings, view_modes
from inkwing.translate import engine
from inkwing.translate.session import TranslationSession
from inkwing.ui.core import menu_art, theme
from inkwing.ui.overlay.actions import OverlayMenus
from inkwing.ui.overlay.policy import OverlayPolicy


class ScrollPreferenceTests(TestCase):
    def setUp(self):
        self.values = {}
        self.enterContext(patch.object(settings, "_read", side_effect=self.values.get))
        self.write = self.enterContext(patch.object(settings, "_write"))

    def test_missing_and_malformed_settings_default_to_dismiss_without_writes(self):
        self.assertTrue(settings.read_flag(settings.LOCK_SCROLL))
        for choice, flag in (
            (None, None),
            (("unknown", winreg.REG_SZ), (2, winreg.REG_DWORD)),
            (("allow", winreg.REG_EXPAND_SZ), (1, winreg.REG_QWORD)),
            ((1, winreg.REG_DWORD), ("0", winreg.REG_SZ)),
        ):
            with self.subTest(choice=choice, flag=flag):
                self.values.update(TranslationScrollMode=choice, LockTranslationScroll=flag)
                self.assertEqual(settings.scroll_mode(), "dismiss")
        self.write.assert_not_called()

    def test_waiting_has_its_own_setting_and_defaults_to_dismiss(self):
        self.values["TranslationScrollMode"] = ("allow", winreg.REG_SZ)
        self.assertEqual(settings.scroll_mode(waiting=True), settings.SCROLL_DISMISS)
        self.values["TranslationWaitScrollMode"] = ("lock", winreg.REG_SZ)
        self.assertEqual(settings.scroll_mode(waiting=True), settings.SCROLL_LOCK)
        self.assertEqual(settings.scroll_mode(), settings.SCROLL_ALLOW)

    def test_legacy_explicit_flags_survive_upgrade(self):
        for flag, expected in ((0, "allow"), (1, "lock")):
            self.values["LockTranslationScroll"] = (flag, winreg.REG_DWORD)
            self.assertEqual(settings.scroll_mode(), expected)
        self.write.assert_not_called()

    def test_new_choice_wins_over_legacy_and_only_writes_the_new_key(self):
        self.assertEqual(settings.SCROLL_MODES, ("dismiss", "lock", "allow"))
        for mode in settings.SCROLL_MODES:
            with self.subTest(mode=mode):
                self.values["LockTranslationScroll"] = (int(mode != "lock"), winreg.REG_DWORD)
                self.values["TranslationScrollMode"] = (mode, winreg.REG_SZ)
                self.assertEqual(settings.scroll_mode(), mode)
                settings.write_choice(settings.SCROLL_MODE, mode, settings.SCROLL_MODES)
                self.write.assert_called_once_with("TranslationScrollMode", winreg.REG_SZ, mode)
                self.write.reset_mock()
        with self.assertRaises(ValueError):
            settings.write_choice(settings.SCROLL_MODE, "unknown", settings.SCROLL_MODES)
        self.write.assert_not_called()


class ScrollMenuTests(TestCase):
    def setUp(self):
        self.enterContext(patch.object(settings, "_read", return_value=None))
        self.actions = Mock()
        self.surface = SimpleNamespace(
            scroll_mode=settings.SCROLL_DISMISS, wait_scroll_mode=settings.SCROLL_DISMISS,
            scroll_active=False, capture_enabled=False
        )
        self.menus = OverlayMenus(
            Mock(), Mock(), TranslationSession(engine.AUTO, view_modes.REPLACE), Mock(),
            OverlayPolicy(), Mock(), self.surface, Mock(), self.actions,
        )

    def entry(self):
        display = next(row for row in self.menus.menu_rows() if row.get("label") == "显示与交互")
        return next(row for row in display["children"]() if row.get("label") == "框选后滚动")

    def test_submenu_reflects_independent_waiting_and_result_settings(self):
        entry = self.entry()
        self.assertEqual((entry["kind"], entry["icon"]), ("cascade", "scroll"))
        self.menus.session.phase = "run"
        for index, label, expected, mode in (
            (0, "出结果前", "锁定滚动", settings.SCROLL_LOCK),
            (1, "出结果后", "滚动并保留结果", settings.SCROLL_ALLOW),
        ):
            self.surface.wait_scroll_mode = settings.SCROLL_LOCK
            self.surface.scroll_mode = settings.SCROLL_ALLOW
            self.surface.scroll_active = True
            self.menus.session.result_ready = bool(index)
            self.assertEqual(self.entry()["detail"], expected)
            stage = entry["children"]()[index]
            self.assertEqual(stage["label"], label)
            self.assertEqual(stage["detail"], expected)
            rows = stage["children"]()
            self.assertEqual([row["kind"] for row in rows], ["radio"] * 3)
            selected = [row for row in rows if row["selected"]]
            self.assertEqual([row["label"] for row in selected], [expected])
            selected[0]["command"]()
            self.actions.set_scroll_mode.assert_called_once_with(mode, waiting=not index)
            self.actions.set_scroll_mode.reset_mock()

    def test_failed_lock_feedback_is_scoped_to_the_current_selection(self):
        self.surface.scroll_mode = settings.SCROLL_LOCK
        self.menus.session.phase = "run"
        self.menus.session.result_ready = True
        self.assertEqual(self.entry()["detail"], "本次未锁定")
        self.surface.scroll_active = True
        self.assertEqual(self.entry()["detail"], "锁定滚动")
        self.surface.scroll_active = False
        self.menus.policy = OverlayPolicy(wheel=False)
        self.assertEqual(self.entry()["detail"], "锁定滚动")

    def test_all_five_languages_render_the_menu_and_each_action(self):
        entry = self.entry()
        stages = entry["children"]()
        rows = [entry, *stages, *stages[0]["children"]()]
        for code in language.NAMES:
            with self.subTest(code=code), patch.object(language, "_current", code):
                if code != "zh":
                    for row in rows:
                        self.assertIn(row["label"], language.catalog(code))
                _, hits = menu_art.render(rows, theme.THEMES[0], scale=1.5)
                self.assertEqual(len(hits), 6)
                self.assertTrue(all(hits))
