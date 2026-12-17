"""Test companion lifetime with isolated kernel objects and in-memory settings."""

import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

from crow_overlay_app.config import settings
from crow_overlay_app.paths import COMPANION_ASSETS
from crow_overlay_app.platform import launcher, win32
from crow_overlay_app.ui.companion import manager as companion, orb
from crow_overlay_app.ui.companion.orb_art import Artwork, Laugh
from crow_overlay_app.ui.companion.orb_store import RegistryStore
from crow_overlay_app.ui.host import AppHost
from crow_overlay_app.ui.core.appearance import ThemeWatch
from crow_overlay_app.config.characters import CHARACTERS


class CompanionTests(unittest.TestCase):
    def setUp(self):
        self.skin = "off"
        self.owner = "Local\\InkwingCompanionTest" + uuid4().hex
        self.enterContext(patch.object(companion, "_OWNER", self.owner))
        self.enterContext(patch.object(settings, "read_choice", side_effect=lambda *_: self.skin))
        self.write = self.enterContext(
            patch.object(settings, "write_choice", side_effect=self.write_skin)
        )
        self.factory = self.enterContext(
            patch.object(companion, "Orb", side_effect=lambda *_, skin, **__: Mock(skin=skin))
        )

    def write_skin(self, key, skin, choices):
        self.assertEqual((key, choices), (settings.COMPANION, settings.COMPANIONS))
        self.skin = skin

    def attach(self):
        root = Mock()
        app = AppHost(root, root.quit)
        self.addCleanup(app.close)
        with patch.object(ThemeWatch, "_arm"), patch.object(ThemeWatch, "_tick"):
            app.observe("test", Mock())
        app.attach_companion()
        return app.companion

    def test_disabled_has_no_timer_or_window_then_reacts_to_welcome(self):
        host = self.attach()
        host.root.after.assert_not_called()
        self.factory.assert_not_called()
        self.assertFalse(win32.event_exists(self.owner))
        self.skin = "crow"
        host.root.bind.assert_not_called()
        host.host.companion_changed()
        self.factory.assert_called_once_with(
            host.host, COMPANION_ASSETS, skin="crow", store=RegistryStore(host.choose)
        )
        host.root.after.assert_called_once_with(240, host.tick)
        host.choose("naiwa")
        self.write.assert_called_once()
        host.orb.apply_skin.assert_called_once_with("naiwa")
        ball = host.orb
        host.choose("off")
        ball.dispose.assert_called_once()
        self.assertFalse(win32.event_exists(self.owner))
        host.root.quit.assert_not_called()
        self.assertIsNone(host.timer)

    def test_only_one_owner_switches_on_notification_then_hands_over(self):
        first = self.attach()
        self.skin = "crow"
        first.host.refresh()
        second = self.attach()
        self.assertIsNone(second.orb)
        self.factory.assert_called_once()
        second.root.after.assert_called_once_with(1500, second.follow)
        self.skin = "naiwa"
        second.host.companion_changed()
        first.tick()
        first.orb.apply_skin.assert_called_once_with("naiwa")
        second.follow()
        self.assertIsNone(second.orb)
        first.close()
        self.assertFalse(win32.event_exists(self.owner))
        second.follow()
        self.assertEqual(second.orb.skin, "naiwa")
        self.assertTrue(win32.event_exists(self.owner))
        second.close()
        self.assertFalse(win32.event_exists(self.owner))

    def test_registry_change_from_peer_deactivates_both(self):
        self.skin = "crow"
        a, b = self.attach(), self.attach()
        self.skin = "off"
        b.host.companion_changed()
        a.tick()
        self.assertIsNone(a.timer)
        self.assertIsNone(b.timer)
        self.assertFalse(win32.event_exists(self.owner))

    def test_missing_asset_releases_owner_without_stopping_host(self):
        self.skin = "naiwa"
        self.factory.side_effect = FileNotFoundError
        with self.assertLogs(level="ERROR"):
            host = self.attach()
        self.assertIsNone(host.orb)
        self.assertFalse(win32.event_exists(self.owner))
        host.root.quit.assert_not_called()

    def test_settings_write_failure_keeps_last_character(self):
        self.skin = "crow"
        host = self.attach()
        self.write.side_effect = OSError
        with patch.object(companion.messagebox, "showwarning") as error:
            host.choose("off")
        error.assert_called_once()
        host.orb.dispose.assert_not_called()

    def test_embedded_badge_commands_never_write_install_folder_or_quit_host(self):
        ball = orb.Orb.__new__(orb.Orb)
        ball.host = Mock()
        ball.root = ball.host.root
        ball.store = RegistryStore(Mock())
        ball.custom = None
        ball.skin, ball.x, ball.y = "crow", -43, 128
        ball.audible = True
        with patch.object(settings, "write_object") as save:
            ball.save()
        save.assert_called_once_with(
            settings.COMPANION_OPTIONS, {"x": -43, "y": 128, "sound": True}
        )
        rows = ball.rows()[-1]["children"]()
        self.assertIn("悬浮球音效", [row.get("label") for row in rows])
        self.assertEqual(rows[-1]["label"], "隐藏悬浮球")
        ball.choose("naiwa")
        ball.store.choose.assert_called_once_with("naiwa")
        rows[-1]["command"]()
        ball.store.choose.assert_called_with("off")
        ball.root.quit.assert_not_called()

    def test_bundled_orb_art_and_laugh_can_be_decoded(self):
        art = Artwork(COMPANION_ASSETS / "naiwa.png", 56)
        for skin in CHARACTERS:
            self.assertEqual(art.button(skin).size, (56, 56))
        laugh = Laugh.load(COMPANION_ASSETS, art.size)
        self.assertIsNotNone(laugh)
        try:
            self.assertEqual(laugh.frame(1).size, (art.size, art.size))
        finally:
            laugh.frames.close()

    def test_frozen_launch_honors_custom_install_folder_and_wakes_existing_peer(self):
        exe = Path(r"D:\应用 135\Inkwing\CrowOverlay.exe")
        with (
            patch.object(launcher.sys, "frozen", True, create=True),
            patch.object(launcher.sys, "executable", str(exe)),
            patch.object(win32, "notify", side_effect=[True, False]),
            patch.object(launcher.subprocess, "Popen") as launch,
        ):
            launcher.show_app()
            launch.assert_not_called()
            launcher.show_app(code=True)
        launch.assert_called_once_with(
            [str(exe), "--code"], cwd=exe.parent, creationflags=launcher.subprocess.CREATE_NO_WINDOW
        )
