"""Check shared service ownership without opening windows or changing the user profile."""

import ast
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, call, patch

from crow_overlay_app.config import language, settings
from crow_overlay_app.ui.core import appearance, menu_art, theme
from crow_overlay_app.ui import host
from crow_overlay_app.ui.companion.orb import Orb
from crow_overlay_app.ui.companion.orb_store import RegistryStore
from crow_overlay_app.updates import jobs


class HostTests(TestCase):
    def setUp(self):
        self.root = Mock()
        self.app = host.AppHost(self.root, self.root.quit)
        self.addCleanup(self.app.close)
        self.enterContext(patch.object(appearance.ThemeWatch, "_arm"))
        self.enterContext(patch.object(appearance, "theme_name", return_value=theme.THEMES[0]))
        self.flag = self.enterContext(patch.object(jobs, "enabled", return_value=True))
        self.skin = self.enterContext(patch.object(host, "read_skin", return_value="off"))
        self.apply = Mock()
        self.app.observe(theme.THEMES[0], self.apply)

    def test_multicast_filters_equal_values_and_allows_unsubscribe(self):
        watch = self.app.watch
        first, second = Mock(), Mock()
        cancel = watch.subscribe(self.skin, first, "off")
        watch.subscribe(self.skin, second, "off")
        self.skin.return_value = "crow"
        watch.refresh()
        watch.refresh()
        cancel()
        cancel()
        self.skin.return_value = "naiwa"
        watch.refresh()
        first.assert_called_once_with("crow")
        self.assertEqual(second.call_args_list, [call("crow"), call("naiwa")])
        self.apply.assert_not_called()
        self.app.close()
        self.skin.return_value = "off"
        watch.refresh()
        self.assertEqual(second.call_count, 2)

    def test_deferred_badge_and_unrelated_writes_skip_repaint(self):
        with patch.object(host, "Companion") as factory:
            self.app.start(defer_companion=True)
            factory.assert_not_called()
            self.app.attach_companion()
            self.app.attach_companion()
            factory.assert_called_once_with(self.app)
            refresh = factory.return_value.refresh
            refresh.assert_called_once_with("off")
            refresh.reset_mock()
            with patch.object(settings, "write_object"), patch.object(settings, "write_text"):
                RegistryStore(Mock()).save("naiwa", x=-3, y=64, sound=False)
                self.app.refresh()
                settings.write_text(settings.LAST_UPDATE, "1234")
                self.app.refresh()
            refresh.assert_not_called()
            self.flag.return_value = False
            self.app.refresh()
            self.assertIsNone(self.app.updates.alarm)
            refresh.assert_not_called()
            self.skin.return_value = "crow"
            self.app.companion_changed()
            self.app.refresh()
            refresh.assert_called_once_with("crow")

    def test_teardown_stops_event_sources_before_dialogs_once(self):
        events = Mock()
        for name in ("watch", "companion", "updates", "welcome", "feedback"):
            setattr(self.app, name, getattr(events, name))
        self.app.close()
        self.app.close()
        self.assertEqual(events.mock_calls, [
            call.watch.close(), call.companion.close(), call.updates.close(),
            call.welcome.close(), call.feedback.close(),
        ])
        self.root.quit.assert_not_called()
        self.root.destroy.assert_not_called()

    def test_orb_update_rows_are_local_only_until_user_checks(self):
        ball = Orb.__new__(Orb)
        ball.host = self.app
        with (
            patch.object(jobs, "available", return_value="2.0.0"),
            patch.object(self.app.updates, "open") as check,
            patch.object(settings, "write_flag") as write,
            patch.object(jobs, "Job") as network,
        ):
            first = ball.rows()
            update = next(row for row in first if row.get("label") == "软件更新")
            self.assertEqual(update["detail_args"], ("2.0.0",))
            actions = update["children"]()
            self.assertEqual([a["label"] for a in actions], ["检查更新…", "每天自动检查"])
            check.assert_not_called()
            actions[1]["command"]()
            write.assert_called_once_with(settings.AUTO_UPDATES, False)
            network.assert_not_called()
            actions[0]["command"]()
            check.assert_called_once_with()

    def test_real_compact_menu_sizing_and_translations(self):
        ball = Orb.__new__(Orb)
        ball.host, ball.skin, ball.audible, ball.custom = self.app, "naiwa", True, None
        ball.store = RegistryStore(Mock())
        with patch.object(jobs, "available", return_value=""):
            rows = ball.rows()
            pages = (rows, rows[-2]["children"](), rows[-1]["children"]())
        for locale in language.NAMES:
            with self.subTest(locale=locale), patch.object(language, "_current", locale):
                for page in pages:
                    for row in page:
                        if locale != "zh" and "label" in row:
                            self.assertIn(row["label"], language.catalog(locale))
                image, hits = menu_art.render(rows, theme.THEMES[1], compact=True)
                self.assertEqual(len([h for h in hits if h]), 5)
                self.assertLessEqual(image.height, 180)
                if locale == "zh":
                    self.assertLessEqual(image.width, 180)

    def test_shared_services_never_attach_to_tk_root(self):
        source = Path(host.__file__).parent
        for path in source.glob("*.py"):
            for node in ast.walk(ast.parse(path.read_bytes())):
                if not isinstance(node, ast.Attribute) or not isinstance(node.ctx, ast.Store):
                    continue
                owner = ast.unparse(node.value)
                self.assertNotIn(owner, {"root", "self.root", "self.win.master"},
                                 f"{path.name}:{node.lineno} {owner}.{node.attr}")
