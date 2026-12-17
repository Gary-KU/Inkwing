"""Gesture separation and in-memory audio checks without sending input or feedback."""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from crow_overlay_app.config import settings
from crow_overlay_app.config.characters import CHARACTERS, NAIWA
from crow_overlay_app.platform import launcher, orb_host, orb_sound, win32
from crow_overlay_app.ui.companion import orb, preview
from crow_overlay_app.ui.companion.orb_art import pose_at
from crow_overlay_app.ui.companion.orb_store import PreviewStore, RegistryStore


class OrbTests(unittest.TestCase):
    def setUp(self):
        ball = self.ball = orb.Orb.__new__(orb.Orb)
        ball.root, ball.menu = Mock(), Mock()
        ball.host = Mock(root=ball.root)
        ball.host.update_row.return_value = dict(
            label="软件更新", kind="cascade", icon="refresh", children=Mock()
        )
        ball.store = RegistryStore(Mock())
        ball.menu.visible.return_value = False
        ball.scale, ball.side, ball.hwnd = 1, 56, 1
        ball.press = ball.pending = None
        ball.x = ball.y = 27
        ball.paint, ball.react, ball.save, ball.end_reaction = Mock(), Mock(), Mock(), Mock()
        self.enterContext(patch.object(orb.orb_host, "double_click_ms", return_value=400))
        self.foreground = self.enterContext(patch.object(orb.orb_host, "foreground", return_value=9))
        self.point = SimpleNamespace(x_root=40, y_root=40)

    def click(self):
        self.ball.down(self.point)
        self.ball.release(self.point)

    def test_double_click_cancels_the_delayed_menu(self):
        self.click()
        self.ball.root.after.assert_called_once_with(400, self.ball.show_menu)
        self.click()
        self.ball.root.after_cancel.assert_called_once()
        self.ball.react.assert_called_once()
        self.assertIsNone(self.ball.pending)

    def test_drag_after_a_click_does_not_laugh_or_open_menu(self):
        self.click()
        self.ball.down(self.point)
        with (
            patch.object(orb.win32, "work_area", return_value=(-1920, 0, 0, 1040)),
            patch.object(orb.win32, "move") as move,
        ):
            self.ball.release(SimpleNamespace(x_root=-1, y_root=1120))
        move.assert_called_once_with(1, -56, 984)
        self.ball.save.assert_called_once()
        self.ball.react.assert_not_called()
        self.assertIsNone(self.ball.pending)

    def test_single_opens_card_once_unless_focus_moved(self):
        self.ball.hidden = False
        self.ball.skin, self.ball.custom, self.ball.audible = "naiwa", None, True
        with patch.object(orb, "theme_name", return_value="day"):
            self.click()
            self.ball.root.after.call_args.args[1]()
            self.ball.menu.open.assert_called_once()
            self.click()
            self.foreground.return_value = 11
            self.ball.root.after.call_args.args[1]()
            self.ball.menu.open.assert_called_once()

    def test_closed_triple_click_only_plays_once(self):
        for _ in range(3):
            self.click()
        self.ball.root.after.call_args.args[1]()
        self.ball.react.assert_called_once()
        self.ball.menu.open.assert_not_called()
        self.ball.menu.close.assert_not_called()

    def test_closed_two_pairs_can_replay(self):
        for _ in range(4):
            self.click()
        self.assertEqual(self.ball.react.call_count, 2)
        self.assertIsNone(self.ball.pending)
        self.ball.menu.close.assert_not_called()

    def test_open_card_single_click_closes_silently_without_reopening(self):
        b = self.ball
        b.menu.visible.return_value = True
        self.click()
        b.menu.close.assert_called_once()
        b.react.assert_not_called()
        b.root.after.assert_called_once_with(400, b.cancel_click)
        b.root.after.call_args.args[1]()
        self.assertIsNone(b.pending)
        b.menu.open.assert_not_called()
        b.react.assert_not_called()

    def test_open_card_double_click_closes_then_plays_only_on_second_release(self):
        b = self.ball
        b.menu.visible.return_value = True
        b.menu.close.side_effect = lambda: setattr(b.menu.visible, "return_value", False)
        b.react.side_effect = lambda: self.assertFalse(b.menu.visible())
        self.point.time = 2050
        self.click()
        b.react.assert_not_called()
        self.point.time += 157
        self.click()
        b.menu.close.assert_called_once()
        b.react.assert_called_once()
        self.assertIsNone(b.pending)
        self.click()
        b.root.after.call_args.args[1]()
        b.react.assert_called_once()
        b.menu.open.assert_not_called()

    def test_slow_click_is_not_a_pair_even_when_the_tk_timer_runs_late(self):
        b = self.ball
        b.menu.visible.return_value = True
        self.point.time = 400
        self.click()
        b.menu.visible.return_value = False
        self.point.time += 401
        self.click()
        b.react.assert_not_called()
        b.root.after.assert_called_with(400, b.show_menu)

    def test_distant_clicks_inside_the_badge_do_not_form_a_pair(self):
        self.click()
        self.point.x_root += 18
        self.click()
        self.ball.react.assert_not_called()

    def test_open_and_close_then_reopen_after_separate_clicks(self):
        b = self.ball
        b.hidden = False
        b.menu.open.side_effect = lambda *_: setattr(b.menu.visible, "return_value", True)
        b.menu.close.side_effect = lambda: setattr(b.menu.visible, "return_value", False)
        with patch.object(orb, "theme_name", return_value="day"):
            for expected in (True, False, True):
                self.click()
                b.root.after.call_args.args[1]()
                self.assertEqual(b.menu.visible(), expected)
        b.react.assert_not_called()

    def test_drag_from_open_card_only_moves_and_dismisses(self):
        b = self.ball
        b.menu.visible.return_value = True
        b.down(self.point)
        with (
            patch.object(orb.win32, "work_area", return_value=(0, 0, 1920, 1080)),
            patch.object(orb.win32, "move") as move,
        ):
            b.release(SimpleNamespace(x_root=94, y_root=40))
        move.assert_called_once_with(1, 81, 27)
        b.menu.close.assert_called_once()
        b.react.assert_not_called()
        b.save.assert_called_once()

    def test_capture_includes_standard_menus_orb_and_reaction(self):
        b = self.ball
        self.assertTrue(orb.Menu.include_in_capture)
        self.assertTrue(orb.OrbMenu(b).include_in_capture)
        b.window, b.motion = Mock(), Mock()
        b.skin, b.laugh, b.custom = "naiwa", None, None
        b.playing = b.audible = False
        b.art = SimpleNamespace(size=136)
        with (
            patch.object(orb.win32, "set_capture") as capture,
            patch.object(orb.win32, "place"),
            patch.object(orb.win32, "animations_enabled", return_value=True),
            patch.object(orb.win32, "work_area", return_value=(0, 0, 1920, 1080)),
            patch.object(orb.win32, "layered_window", return_value=42),
        ):
            b.show()
            capture.assert_called_once_with(b.hwnd, include=True)
            capture.reset_mock()
            orb.Orb.react(b)
            capture.assert_called_once_with(42, include=True)

    def test_snipper_keeps_submenu_until_focus_returns(self):
        b = self.ball
        b.view, b.window = Mock(), Mock()
        menu = orb.OrbMenu(b)
        win = menu.win = Mock()
        win.focus_displayof.return_value = None
        menu.stack.append(([], "Preview", 0))
        with patch.object(orb_host, "capture_active", side_effect=[True, False]):
            menu.check_focus(win)
            self.assertTrue(menu.visible())
            self.assertEqual(len(menu.stack), 1)
            b.root.after.assert_called_once_with(320, menu.check_focus, win)
            menu.check_focus(win)
            self.assertFalse(menu.visible())
            self.assertFalse(menu.stack)
            menu.check_focus(win)  # Ignore callbacks from closed windows.

    def test_fullscreen_presentation_still_hides_orb_but_picker_does_not(self):
        def rect(hwnd, out):
            out._obj.right = 1920
            out._obj.bottom = 1080
            return True

        def monitor(handle, out):
            out._obj.screen.right = 1920
            out._obj.screen.bottom = 1080
            return True

        def window_class(hwnd, buffer, size):
            buffer.value = "TkTopLevel" if hwnd == 9 else "OtherApp"

        with (
            patch.object(orb_host, "_class_name", side_effect=window_class),
            patch.object(win32, "is_picker", side_effect=[True, False, False]),
            patch.object(orb_host, "_monitor"),
            patch.object(orb_host, "_get_rect", side_effect=rect),
            patch.object(orb_host, "_info", side_effect=monitor),
            patch.object(orb_host, "_owner", return_value=1),
            patch.object(orb_host, "_snipper", side_effect=[True, False]),
        ):
            self.assertFalse(orb_host.fullscreen(1))
            self.foreground.return_value = 10
            self.assertFalse(orb_host.fullscreen(1))
            self.assertTrue(orb_host.fullscreen(1))

    def test_snipping_tool_detection_caches_the_result_and_closes_the_handle(self):
        def queried(handle, flags, path, size):
            path.value = r"C:\Windows\SnippingTool.exe"
            return True

        orb_host._snipper.cache_clear()
        self.addCleanup(orb_host._snipper.cache_clear)
        with (
            patch.object(orb_host, "_open", return_value=321) as opened,
            patch.object(orb_host, "_image", side_effect=queried),
            patch.object(orb.win32, "close_handle") as closed,
        ):
            self.assertTrue(orb_host._snipper(574))
            self.assertTrue(orb_host._snipper(574))
            opened.assert_called_once_with(0x1000, False, 574)
            closed.assert_called_once_with(321)

    def test_badge_has_correct_name_and_recording_can_be_absent(self):
        self.assertEqual(CHARACTERS[NAIWA].label, "奶蛙")
        self.assertEqual(settings.COMPANIONS, ("off", "crow", "naiwa"))
        with patch("wave.open", side_effect=FileNotFoundError):
            self.assertIsNone(orb.Laugh.load(Path("mock"), 157))

    def test_compact_menu_routes_actions_through_host_and_launcher(self):
        b = self.ball
        self.assertTrue(orb.OrbMenu.compact)
        rows = b.rows()
        self.assertEqual(rows[2], {"kind": "separator"})
        self.assertEqual(
            [(r["label"], r["icon"]) for r in rows if "label" in r],
            [
                ("翻译工具栏", "single"), ("代码解读", "code"), ("使用反馈…", "feedback"),
                ("软件更新", "refresh"), ("悬浮球设置", "settings"),
            ],
        )
        self.assertIs(rows[4], b.host.update_row.return_value)
        with patch.object(launcher, "show_app") as show:
            rows[0]["command"]()
            rows[1]["command"]()
            self.assertEqual(show.call_args_list, [call(code=False), call(code=True)])
        rows[3]["command"]()
        b.host.open_feedback.assert_called_once_with()

    def test_settings_keep_skin_switch_sound_and_per_character_controls(self):
        b = self.ball
        b.skin, b.custom, b.audible = "naiwa", (b"example", 1), True
        rows = b.rows()[-1]["children"]()
        options = {r["label"]: r for r in rows if "label" in r}
        self.assertEqual(
            list(options),
            ["墨翎小乌鸦", "奶蛙", "悬浮球音效", "自选笑声…", "恢复默认笑声", "隐藏悬浮球"],
        )
        self.assertEqual([r["selected"] for r in rows if r.get("kind") == "radio"], [False, True])
        options["墨翎小乌鸦"]["command"]()
        b.store.choose.assert_called_once_with("crow")
        with patch.object(orb_sound, "stop") as stop:
            options["悬浮球音效"]["command"]()
            stop.assert_called_once_with()
        self.assertFalse(b.audible)
        options["恢复默认笑声"]["command"]()
        self.assertIsNone(b.custom)
        b.skin = "crow"
        self.assertNotIn("自选笑声…", [row.get("label") for row in b.settings_rows()])
        options["隐藏悬浮球"]["command"]()
        b.store.choose.assert_called_with("off")
        b.root.quit.assert_not_called()

    def test_preview_quit_preserves_feedback(self):
        host = self.ball.host
        with patch.object(preview, "messagebox") as dialogs:
            preview._quit_preview(host)
            host.open_feedback.assert_called_once_with()
            dialogs.showinfo.assert_called_once()
            host.root.quit.assert_not_called()
            host.feedback = None
            preview._quit_preview(host)
            host.root.quit.assert_called_once()

    def test_laugh_pose_and_return_to_rest(self):
        self.assertEqual([pose_at(t) for t in (0, .07, .18, .29, .4, 1.5)], [0, 1, 2, 1, 2, 0])

    def test_custom_audio_is_limited_and_checked(self):
        sound = orb_sound.clip("naiwa")
        normalized, duration = orb_sound.short_wav(sound)
        self.assertEqual(duration, 1.2)
        self.assertTrue(normalized.startswith(b"RIFF"))
        for invalid in (b"hello", sound[:-4], b"\x00" * 1_000_001):
            with self.assertRaises(ValueError):
                orb_sound.short_wav(invalid)

    def test_preview_options_never_read_or_write_the_installed_profile(self):
        with (
            patch.object(settings, "_read", side_effect=AssertionError("unexpected HKCU read")),
            patch.object(settings, "_write", side_effect=AssertionError("unexpected HKCU write")),
            patch.object(Path, "read_text", return_value='{"skin":"crow","sound":false}'),
            patch.object(Path, "write_text", autospec=True) as save,
        ):
            store = PreviewStore(Path("mock"), Mock())
            self.assertEqual(store.skin, "crow")
            self.assertFalse(store.load()["sound"])
            store.save("naiwa", x=-47, y=721, sound=True)
            self.assertEqual(save.call_args.args[0], Path("mock/preview.json"))
            self.assertEqual(
                json.loads(save.call_args.args[1]),
                {"skin": "naiwa", "x": -47, "y": 721, "sound": True},
            )
            self.assertEqual(store.exit_label, "退出悬浮球预览")

    def test_missing_or_malformed_preview_preferences_fall_back_silently(self):
        with patch.object(Path, "read_text", side_effect=[OSError, "[", "[]", '{"skin":{}}']):
            for _ in range(4):
                self.assertEqual(PreviewStore(Path("mock"), Mock()).skin, "naiwa")

    def test_preview_runs_its_own_loop_without_starting_app_services(self):
        folder = Path("mock")
        root = Mock()
        host = Mock(root=root, feedback=None)
        with (
            patch.object(preview.language, "initialize"),
            patch.object(preview.tk, "Tk", return_value=root),
            patch.object(win32, "enable_dpi_awareness"),
            patch.object(win32, "create_event", return_value=(91, False)),
            patch.object(win32, "signalled", return_value=False),
            patch.object(win32, "close_handle") as closed,
            patch.object(Path, "read_text", side_effect=FileNotFoundError),
            patch.object(preview, "AppHost", return_value=host) as create_host,
            patch.object(preview, "Orb") as create_badge,
        ):
            def mainloop():
                owner, assets, store, skin = create_badge.call_args.args
                self.assertEqual((owner, assets, skin), (host, folder, "naiwa"))
                self.assertIsInstance(store, PreviewStore)
                store.choose("crow")
                store.choose("off")

            root.mainloop.side_effect = mainloop
            preview.run(folder)
        create_host.assert_called_once_with(root, root.quit)
        host.start.assert_not_called()
        host.observe.assert_not_called()
        create_badge.return_value.apply_skin.assert_called_once_with("crow")
        create_badge.return_value.save.assert_called_once_with()
        create_badge.return_value.dispose.assert_called_once_with()
        host.close.assert_called_once_with()
        root.quit.assert_called_once_with()
        root.destroy.assert_called_once_with()
        closed.assert_called_once_with(91)

    def test_second_preview_wakes_the_first_without_creating_windows(self):
        with (
            patch.object(preview.language, "initialize"),
            patch.object(preview.tk, "Tk") as create_root,
            patch.object(win32, "enable_dpi_awareness"),
            patch.object(win32, "create_event", return_value=(92, True)) as create_event,
            patch.object(win32, "signal") as wake,
            patch.object(win32, "close_handle") as closed,
        ):
            preview.run(Path("mock"))
        create_event.assert_called_once_with(r"Local\InkwingMascotPreview")
        create_root.assert_not_called()
        wake.assert_called_once_with(92)
        closed.assert_called_once_with(92)

    def test_failed_preview_start_releases_host_interpreter_and_signal(self):
        root = Mock()
        with (
            patch.object(preview.language, "initialize"),
            patch.object(preview.tk, "Tk", return_value=root),
            patch.object(win32, "enable_dpi_awareness"),
            patch.object(win32, "create_event", return_value=(93, False)),
            patch.object(win32, "close_handle") as closed,
            patch.object(Path, "read_text", side_effect=FileNotFoundError),
            patch.object(preview, "AppHost") as host,
            patch.object(preview, "Orb", side_effect=FileNotFoundError),
            self.assertRaises(FileNotFoundError),
        ):
            preview.run(Path("mock"))
        root.mainloop.assert_not_called()
        host.return_value.close.assert_called_once_with()
        root.destroy.assert_called_once_with()
        closed.assert_called_once_with(93)
