"""Gesture separation and in-memory audio checks without sending input or feedback."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from crow_overlay_app.platform import orb_host, orb_sound
from crow_overlay_app.ui import orb
from crow_overlay_app.ui.orb_art import pose_at


class OrbTests(unittest.TestCase):
    def setUp(self):
        ball = self.ball = orb.Orb.__new__(orb.Orb)
        ball.root, ball.menu = Mock(), Mock()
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

    def test_open_card_click_closes_before_reaction_and_ignores_burst(self):
        b = self.ball
        b.menu.visible.return_value = True
        b.menu.close.side_effect = lambda: setattr(b.menu.visible, "return_value", False)
        b.react.side_effect = lambda: self.assertFalse(b.menu.visible())
        with patch.object(orb, "monotonic", return_value=10) as clock:
            self.click()
            b.menu.close.assert_called_once()
            b.react.assert_called_once()
            self.click()
            self.click()
            b.react.assert_called_once()
            b.root.after.assert_not_called()
            self.assertIsNone(b.pending)
            clock.return_value = 11
            self.click()
            b.root.after.assert_called_once_with(400, b.show_menu)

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

    def test_capture_includes_orb_menu_and_reaction_only(self):
        b = self.ball
        self.assertFalse(orb.Menu.include_in_capture)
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

        def layered(hwnd, color_key, alpha, flags):
            alpha._obj.value = 74
            flags._obj.value = 2
            return True

        def window_class(hwnd, buffer, size):
            buffer.value = "TkTopLevel" if hwnd == 9 else "OtherApp"

        with (
            patch.object(orb_host, "_class_name", side_effect=window_class),
            patch.object(orb_host, "_layer_attributes", side_effect=layered),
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
        self.assertEqual(orb.SKINS["naiwa"], "奶蛙")
        with patch("wave.open", side_effect=FileNotFoundError):
            self.assertIsNone(orb.Laugh.load(Path("mock"), 157))

    def test_menu_opens_draft_only_and_quit_preserves_it(self):
        self.ball.skin, self.ball.custom, self.ball.audible = "naiwa", None, True
        with patch.object(orb, "open_feedback") as feedback, patch.object(orb, "messagebox"):
            self.ball.rows()[0]["command"]()
            feedback.assert_called_once_with(self.ball.root)
            self.ball.exit()
            self.ball.root.quit.assert_not_called()
            self.ball.root.feedback = None
            self.ball.exit()
            self.ball.root.quit.assert_called_once()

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

    def test_missing_preferences_are_inert(self):
        with patch.object(Path, "read_text", side_effect=OSError):
            self.assertEqual(orb.load_options(Path("preview.json")), {})
