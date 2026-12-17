"""Exercise welcome and sign-in flows without registering a real startup task."""

import gc
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from crow_overlay_app.config import language, settings
from crow_overlay_app.platform import hotkeys, startup, win32
from crow_overlay_app.ui.dialogs import welcome, welcome_art, welcome_view
from crow_overlay_app.ui.host import AppHost
from crow_overlay_app.updates import jobs


class WelcomeTests(unittest.TestCase):
    def setUp(self):
        self.values = {}
        self.enterContext(
            patch.object(welcome.greetings, "local_greeting", return_value="Bonjour")
        )
        registry = self.enterContext(patch.object(settings, "winreg"))
        registry.REG_SZ = 1
        registry.REG_DWORD = 4
        registry.QueryInfoKey.side_effect = lambda key: (0, len(self.values), 0)

        def query(key, name):
            if name not in self.values:
                raise FileNotFoundError(name)
            return self.values[name]

        registry.QueryValueEx.side_effect = query
        registry.SetValueEx.side_effect = lambda key, name, zero, kind, val: self.values.update(
            {name: (val, kind)}
        )
        registry.DeleteValue.side_effect = lambda key, name: self.values.pop(name)
        self.enterContext(patch.object(startup, "enabled", return_value=False))
        self.register = self.enterContext(patch.object(startup, "set_enabled"))
        self.enterContext(patch.object(language, "system_language", return_value="zh"))
        self.enterContext(patch.object(language, "_current", "en"))
        self.enterContext(patch.object(win32, "work_area", return_value=(0, 0, 1920, 1040)))
        self.enterContext(patch.object(win32, "animations_enabled", return_value=False))
        self.enterContext(patch.object(win32, "foreground"))
        self.enterContext(patch.object(tk.Tk, "deiconify"))
        self.enterContext(patch.object(tk.Toplevel, "deiconify"))
        self.enterContext(patch.object(tk.Tk, "focus_force"))
        self.enterContext(patch.object(tk.Toplevel, "focus_force"))
        self.enterContext(patch.object(jobs, "online", return_value=True))
        self.alert = self.enterContext(patch.object(welcome, "messagebox"))

    @classmethod
    def tearDownClass(cls):
        gc.collect()

    def page(self, scale=1):
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.tk.call("tk", "scaling", 96 * scale / 72)
        self.page_obj = welcome.Welcome(self.root, initial=True)
        self.addCleanup(self.close_page)
        return self.page_obj

    def close_page(self):
        if self.root is tk._default_root:
            self.root.destroy()

    def test_new_profile_preview_and_cancel_dont_write(self):
        page = self.page()
        self.assertFalse(settings.has_preferences())
        self.assertEqual(page.choice, welcome.Choices("system", True, False))
        self.assertEqual(page.view.heading["text"], "Bonjour")
        page.choose("en")
        self.assertEqual(page.view.heading["text"], "Hello")
        page.choose("zh")
        self.assertEqual(page.view.options["system"][1]["text"], "系统默认")
        self.assertTrue(language.english())
        page.view.cards["daily"].switch.invoke()
        page.view.cards["logon"].switch.invoke()
        page.close()
        self.assertFalse(page.accepted)
        self.assertEqual(self.values, {})
        self.register.assert_not_called()

    def test_get_started_saves_before_imports_and_never_needs_a_startup_write_by_default(self):
        page = self.page()
        page.accept()
        self.assertTrue(page.accepted)
        self.assertTrue(settings.has_preferences())
        self.assertEqual(language.preference(), "system")
        self.register.assert_not_called()
        with patch.object(welcome.tk, "Tk", side_effect=AssertionError("repeated welcome")):
            self.assertTrue(welcome.before_launch([]))
            self.assertTrue(welcome.before_launch(["--code"]))

    def test_opt_out_and_explicit_sign_in(self):
        page = self.page()
        page.choose("en")
        page.view.action.invoke()
        self.assertEqual(page.step, 1)
        page.view.picker.choose(welcome.THEMES[2])
        page.view.action.invoke()
        self.assertEqual(page.step, 2)
        page.view.companions.choose("naiwa")
        page.view.action.invoke()
        self.assertEqual(page.step, 3)
        page.view.cards["daily"].switch.invoke()
        page.view.action.invoke()
        self.assertEqual(page.step, 4)
        self.assertFalse(self.values)
        page.view.cards["logon"].switch.invoke()
        page.view.action.invoke()
        self.register.assert_called_once_with(True)
        self.assertFalse(settings.read_flag(settings.AUTO_UPDATES))
        self.assertEqual(welcome.theme_name(), welcome.THEMES[2])
        self.assertEqual(welcome.Choices.load().companion, "naiwa")
        language.initialize([])
        self.assertTrue(language.english())
        self.assertEqual(language.preference(), "en")

    def test_sign_in_conflict_rolls_back_and_keeps_choices_editable(self):
        page = self.page()
        page.next_step()
        page.next_step()
        page.view.companions.choose("crow")
        page.view.cards["daily"].switch.invoke()
        page.view.cards["logon"].switch.invoke()
        self.register.side_effect = FileExistsError()
        page.accept()
        self.alert.showwarning.assert_called_once()
        self.assertFalse(page.accepted)
        self.assertEqual(self.values, {})
        page.view.cards["logon"].switch.invoke()
        page.accept()
        self.assertTrue(page.accepted)
        self.assertFalse(settings.read_flag(settings.AUTO_UPDATES))
        self.assertEqual(welcome.Choices.load().companion, "crow")
        self.register.assert_called_once_with(True)

    def test_old_preferences_and_noninteractive_entrypoints_skip_welcome(self):
        with patch.object(welcome.tk, "Tk", side_effect=AssertionError("wrong launch path")):
            for flag in ("--verify", "--offline", "--test", "--capture", "--startup"):
                self.assertTrue(welcome.before_launch([flag, "--welcome"]))
            settings.write_text(settings.APPEARANCE, "暗夜磨砂")
            self.assertTrue(welcome.before_launch([]))
            self.assertTrue(welcome.before_launch([], reader=True))
            self.assertNotIn(language.PREFERENCE, self.values)

    def test_logon_never_wakes_an_existing_app(self):
        with (
            patch.object(win32, "create_event", return_value=(24, True)),
            patch.object(win32, "signal") as signal,
            patch.object(win32, "close_handle"),
        ):
            peer = hotkeys.StartupSignal(notify_existing=False)
            self.assertFalse(peer.owner)
            peer.close()
            signal.assert_not_called()
            hotkeys.StartupSignal().close()
            signal.assert_called_once_with(24)

    def test_second_first_launch_raises_existing_page(self):
        with (
            patch.object(win32, "enable_dpi_awareness"),
            patch.object(win32, "create_event", return_value=(50, True)),
            patch.object(win32, "signal") as notify,
            patch.object(win32, "close_handle") as close,
        ):
            self.assertFalse(welcome.before_launch(["--code"]))
            notify.assert_called_once_with(50)
            close.assert_called_once_with(50)

    def test_capacity_and_live_preview_on_high_dpi(self):
        for scale in (1, 1.25, 1.5, 2):
            with self.subTest(scale=scale):
                page = self.page(scale)
                for code in language.CHOICES:
                    page.choose(code)
                    page.win.update_idletasks()
                    self.assertLessEqual(page.win.winfo_reqheight() + round(36 * scale), 1040)
                    self.assertLessEqual(page.win.winfo_reqwidth(), round(581 * scale))
                    self.assertLess(page.view.cards["daily"].caption.winfo_reqwidth(), round(450 * scale))
                page.close()

    def test_each_language_drives_every_step_and_back_preserves_draft(self):
        page = self.page()
        for locale in language.NAMES:
            page.choose(locale)
            self.assertEqual(page.view.heading["text"], welcome.greetings.greeting(locale))
            page.view.action.invoke()
            self.assertEqual(page.view.heading["text"], language.localized(locale, "选择外观"))
            for name, tile in page.view.picker.tiles.items():
                self.assertEqual(tile["text"], language.localized(locale, name))
            page.view.action.invoke()
            self.assertEqual(page.view.heading["text"], language.localized(locale, "选择桌面伙伴"))
            for key, label in (("off", "不显示"), ("crow", "墨翎小乌鸦"), ("naiwa", "奶蛙")):
                tile = page.view.companions.tiles[key]
                self.assertEqual(tile["text"], language.localized(locale, label))
                self.assertTrue(tile["image"])
            page.view.companions.choose("naiwa")
            page.view.action.invoke()
            self.assertEqual(page.view.heading["text"], language.localized(locale, "自动检查更新"))
            page.view.cards["daily"].switch.invoke()
            previous = page.choice.daily
            page.view.action.invoke()
            self.assertEqual(page.view.action.title, language.localized(locale, "开始使用"))
            self.assertEqual(page.view.heading["text"], language.localized(locale, "开机自启动"))
            page.view.back.invoke()
            self.assertEqual(page.view.cards["daily"].switch.switch, previous)
            page.view.back.invoke()
            self.assertEqual(page.view.companions.selected, "naiwa")
            page.view.back.invoke()
            page.view.back.invoke()
            self.assertEqual(page.step, 0)
            self.assertEqual(page.choice.locale, locale)
            self.assertFalse(self.values)
            self.register.assert_not_called()
        page.close()

    def test_rapid_navigation_and_switch_reversal(self):
        page = self.page()
        with (
            patch.object(win32, "animations_enabled", return_value=True),
            patch.object(win32, "_begin_period", return_value=0),
            patch.object(win32, "_end_period") as end,
        ):
            page.show()
            page.next_step()
            page.next_step()
            page.next_step()
            switch = page.view.cards["daily"].switch
            switch.invoke()
            self.assertFalse(page.choice.daily)
            self.assertFalse(switch.switch)
            page.motion.clock.tracks["daily"][2](0.5)
            self.assertAlmostEqual(switch.switch_position, 0.5)
            switch.invoke()
            self.assertTrue(page.choice.daily)
            self.assertAlmostEqual(switch.switch_position, 0.5)
            page.next_step()
            page.previous()
            self.assertEqual(page.step, 3)
            self.assertEqual(set(page.motion.clock.tracks), {"page", "daily"})
            page.close()
            end.assert_called_once_with(1)
            self.assertIsNone(page.motion.clock.timer)
            self.assertFalse(self.values)

    def test_rim_click_and_unchanged_selection_avoid_repaint(self):
        page = self.page()
        corner = page.view.options["ja"][0].master.corners[0][0]
        page.view._hit_choice(SimpleNamespace(widget=corner))
        self.assertEqual(page.choice.locale, "ja")
        with patch.object(welcome_view, "retint") as repaint:
            page.choose("ja")
            page._localize()
            repaint.assert_not_called()
        page.next_step()
        page.motion.pose(0.5)
        page.motion.pose(1.0)
        self.assertEqual(page.motion.progress, 1.0)
        self.assertIs(page.motion.badge, page.motion.badges[1])
        self.assertIsNone(page.motion.clock.timer)
        page.close()

    def test_page_reversal_reuses_the_live_pose_and_single_refresh_clock(self):
        page = self.page()
        motion = page.motion
        clock = motion.clock
        with (
            patch.object(win32, "animations_enabled", return_value=True),
            patch.object(win32, "refresh_hz", return_value=144),
            patch.object(win32, "_begin_period", return_value=0),
            patch.object(win32, "_end_period") as end,
            patch.object(welcome_art, "mark", side_effect=AssertionError("rebuilt badge")),
        ):
            page.show()
            self.assertAlmostEqual(clock.period, 1 / 144)
            timer = clock.timer
            self.assertEqual(clock.tracks["page"][1], 0.38)
            page.next_step()
            _, duration, pose = clock.tracks["page"]
            self.assertEqual(duration, 0.32)
            pose(0.19)
            position, pressure = motion.progress, motion.press
            self.assertTrue(0 < position < 1)
            pixels = motion.badge.tobytes()
            page.previous()
            self.assertAlmostEqual(motion.progress, position)
            self.assertAlmostEqual(motion.press, pressure)
            self.assertEqual(motion.badge.tobytes(), pixels)
            self.assertEqual(clock.timer, timer)
            clock.tracks["page"][2](1.0)
            self.assertIs(motion.badge, motion.badges[0])
            self.assertEqual((motion.progress, motion.press), (0, 0))
            page.close()
            end.assert_called_once_with(1)
            self.assertFalse(clock.tracks)
            self.assertIsNone(clock.timer)

    def test_reduced_motion_keeps_targets_and_finishes_without_a_timer(self):
        page = self.page()
        page.show()
        for index in range(1, 5):
            page.next_step()
            self.assertEqual(page.motion.progress, index)
            self.assertIs(page.motion.badge, page.motion.badges[index])
            self.assertIsNone(page.motion.clock.timer)
        switch = page.view.cards["logon"].switch
        switch.invoke()
        self.assertIsNone(switch.switch_position)
        self.assertTrue(switch.switch)
        self.assertIsNone(page.motion.clock.timer)
        page.close()

    def test_theme_preview_is_private_and_survives_navigation(self):
        settings.write_text(settings.APPEARANCE, "深色编辑器")
        page = self.page()
        self.assertEqual(page.view.theme.name, welcome.THEMES[1])
        page.next_step()
        for name in welcome.THEMES:
            page.view.picker.choose(name)
            self.assertEqual(page.view.theme.name, name)
            self.assertEqual(page.view.canvas["bg"], page.view.theme.bg)
            self.assertEqual(page.view.action.color, page.view.theme.primary)
            self.assertEqual(page.view.cards["daily"].switch.theme, page.view.theme)
            self.assertEqual(settings.read_text(settings.APPEARANCE), "深色编辑器")
        page.next_step()
        page.previous()
        page.previous()
        self.assertEqual(page.view.options["system"][2]["fg"], page.view.theme.primary)
        self.assertEqual(page.choice.appearance, welcome.THEMES[2])
        page.close()
        self.assertEqual(settings.read_text(settings.APPEARANCE), "深色编辑器")

    def test_reopen_settings_is_single_instance_and_preserves_other_process_changes(self):
        settings.write_text(language.PREFERENCE, "en")
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        host = AppHost(root, root.quit, reader=True)
        self.addCleanup(host.close)
        host.updates.preferences_changed = callback = Mock()
        host.open_welcome()
        page = host.welcome
        host.open_welcome()
        self.assertIs(host.welcome, page)
        self.assertTrue(page.reader)
        settings.write_text(language.PREFERENCE, "zh")
        settings.write_text(settings.APPEARANCE, welcome.THEMES[1])
        settings.write_text(settings.COMPANION, "crow")
        page.view.cards["daily"].switch.invoke()
        with patch.object(host, "companion_changed") as changed:
            page.accept()
            changed.assert_not_called()
        self.assertIsNone(host.welcome)
        self.assertEqual(language.preference(), "zh")
        self.assertEqual(welcome.theme_name(), welcome.THEMES[1])
        self.assertEqual(welcome.Choices.load().companion, "crow")
        callback.assert_called_once_with(False)
        self.register.assert_not_called()

    def test_reopened_picker_commits_and_notifies_only_after_a_successful_save(self):
        settings.write_choice(settings.COMPANION, "naiwa", settings.COMPANIONS)
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        host = AppHost(root, root.quit)
        self.addCleanup(host.close)
        host.open_welcome()
        page = host.welcome
        page.next_step()
        page.next_step()
        self.assertEqual(page.view.companions.selected, "naiwa")
        page.view.companions.choose("off")
        self.assertEqual(settings.read_text(settings.COMPANION), "naiwa")
        page.view.cards["logon"].switch.invoke()
        self.register.side_effect = PermissionError()
        with patch.object(host, "companion_changed") as changed:
            page.accept()
            changed.assert_not_called()
            self.assertEqual(settings.read_text(settings.COMPANION), "naiwa")
            page.view.cards["logon"].switch.invoke()
            page.accept()
            changed.assert_called_once_with()
        self.assertEqual(settings.read_text(settings.COMPANION), "off")

    def test_companion_preview_is_private_and_invalid_preferences_are_ignored(self):
        settings.write_text(settings.COMPANION, "other")
        page = self.page()
        page.next_step()
        page.next_step()
        self.assertEqual(page.choice.companion, "off")
        page.view.companions.choose("crow")
        self.assertEqual(page.choice.companion, "crow")
        page.close()
        self.assertEqual(settings.read_text(settings.COMPANION), "other")
        with self.assertRaises(ValueError):
            settings.save_welcome(language.PREFERENCE, "ja", True, Mock(), companion="other")
        self.assertEqual(self.values, {settings.COMPANION: ("other", 1)})
