"""Exercise scroll preferences and menu commands without a desktop or real registry."""

import winreg
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from crow_overlay_app.config import language, settings, view_modes
from crow_overlay_app.translate import engine
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.ui.core import menu_art, theme
from crow_overlay_app.ui.overlay.actions import OverlayMenus
from crow_overlay_app.ui.overlay.policy import OverlayPolicy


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
            scroll_mode=settings.SCROLL_DISMISS, scroll_active=False, capture_enabled=False
        )
        self.menus = OverlayMenus(
            Mock(), Mock(), TranslationSession(engine.AUTO, view_modes.REPLACE), Mock(),
            OverlayPolicy(), Mock(), self.surface, Mock(), self.actions,
        )

    def entry(self):
        display = next(row for row in self.menus.menu_rows() if row.get("label") == "显示与交互")
        return next(row for row in display["children"]() if row.get("label") == "框选后滚动")

    def test_submenu_reflects_changes_and_routes_each_choice(self):
        entry = self.entry()
        self.assertEqual((entry["kind"], entry["icon"]), ("cascade", "scroll"))
        for mode, label in zip(
            settings.SCROLL_MODES, ("结束翻译并滚动", "锁定滚动", "允许滚动"), strict=True
        ):
            self.surface.scroll_mode = mode
            self.assertEqual(self.entry()["detail"], label)
            rows = entry["children"]()
            self.assertEqual([row["kind"] for row in rows], ["radio"] * 3)
            selected = [row for row in rows if row["selected"]]
            self.assertEqual([row["label"] for row in selected], [label])
            selected[0]["command"]()
            self.actions.set_scroll_mode.assert_called_once_with(mode)
            self.actions.set_scroll_mode.reset_mock()

    def test_failed_lock_feedback_is_scoped_to_the_current_selection(self):
        self.surface.scroll_mode = settings.SCROLL_LOCK
        self.menus.session.phase = "run"
        self.assertEqual(self.entry()["detail"], "本次未锁定")
        self.surface.scroll_active = True
        self.assertEqual(self.entry()["detail"], "锁定滚动")
        self.surface.scroll_active = False
        self.menus.policy = OverlayPolicy(wheel=False)
        self.assertEqual(self.entry()["detail"], "锁定滚动")

    def test_all_five_languages_render_the_menu_and_each_action(self):
        entry = self.entry()
        rows = [entry, *entry["children"]()]
        for code in language.NAMES:
            with self.subTest(code=code), patch.object(language, "_current", code):
                if code != "zh":
                    for row in rows:
                        self.assertIn(row["label"], language.catalog(code))
                _, hits = menu_art.render(rows, theme.THEMES[0], scale=1.5)
                self.assertEqual(len(hits), 4)
                self.assertTrue(all(hits))
