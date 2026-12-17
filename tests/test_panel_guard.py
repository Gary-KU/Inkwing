"""Live translation must not read ordinary Inkwing panels, even in a peer process."""

import ctypes as ct
from ctypes import wintypes as wt
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

from PIL import Image

from crow_overlay_app.config import view_modes
from crow_overlay_app.platform import win32
from crow_overlay_app.translate import engine
from crow_overlay_app.translate.session import TranslationSession
from crow_overlay_app.ui.overlay.flow import TranslationFlow


class PanelWindowTests(TestCase):
    def test_titlebar_marks_once_and_removes_only_on_toplevel_destroy(self):
        window = Mock()
        with (
            patch.object(win32, "get_hwnd", return_value=12),
            patch.object(win32, "_get_prop", side_effect=[None, 1]),
            patch.object(win32, "_set_prop", return_value=True) as mark,
            patch.object(win32, "_remove_prop") as clear,
            patch.object(win32, "_attribute"),
            patch.object(win32, "set_capture") as affinity,
        ):
            win32.titlebar(window, True, "#202124", transient=True)
            win32.titlebar(window, False, "#fafafa")
            mark.assert_called_once_with(12, win32._PANEL_PROPERTY, 1)
            affinity.assert_not_called()
            window.bind.assert_called_once()
            callback = window.bind.call_args.args[1]
            callback(SimpleNamespace(widget=object()))
            clear.assert_not_called()
            callback(SimpleNamespace(widget=window))
            clear.assert_called_once_with(12, win32._PANEL_PROPERTY)

    def test_unmarked_panel_falls_back_to_capture_exclusion(self):
        with (
            patch.object(win32, "get_hwnd", return_value=13),
            patch.object(win32, "_get_prop", return_value=None),
            patch.object(win32, "_set_prop", return_value=False),
            patch.object(win32, "_attribute"),
            patch.object(win32, "set_capture") as affinity,
        ):
            win32.titlebar(Mock(), False, "#ffffff")
            affinity.assert_called_once_with(13)

    def test_only_visible_marked_panels_intersecting_the_selection_block_capture(self):
        region = (-270, -30, -70, 80)
        bounds = wt.RECT(-300, -100, -269, -29)

        def enumerate_windows(visit, data):
            return all(visit(handle, data) for handle in (100, 201))

        def rect(hwnd, target):
            ct.memmove(target, ct.byref(bounds), ct.sizeof(bounds))
            return True

        def cloaked(hwnd, key, target, size):
            ct.cast(target, ct.POINTER(wt.DWORD))[0] = 1
            return 0

        with (
            patch.object(win32, "_enum_windows", side_effect=enumerate_windows) as visit,
            patch.object(win32, "_get_prop", side_effect=lambda hwnd, _: hwnd == 201),
            patch.object(win32, "_visible", return_value=True) as shown,
            patch.object(win32, "_minimized", return_value=False) as iconic,
            patch.object(win32, "_get_rect", side_effect=rect) as read,
            patch.object(win32, "_get_attr", return_value=0) as dwm,
        ):
            self.assertTrue(win32.panel_overlaps(region))
            self.assertEqual(read.call_count, 1)
            bounds.right = -270  # A shared edge does not cover any pixel.
            self.assertFalse(win32.panel_overlaps(region))
            bounds.right = -269
            shown.return_value = False
            self.assertFalse(win32.panel_overlaps(region))
            shown.return_value = iconic.return_value = True
            self.assertFalse(win32.panel_overlaps(region))
            iconic.return_value = False
            dwm.side_effect = cloaked
            self.assertFalse(win32.panel_overlaps(region))
            dwm.side_effect = None
            dwm.return_value = -1
            self.assertTrue(win32.panel_overlaps(region))
            read.side_effect = None
            read.return_value = False
            self.assertTrue(win32.panel_overlaps(region))
            visit.side_effect = None
            visit.return_value = False
            self.assertTrue(win32.panel_overlaps(region))


class LivePanelGuardTests(TestCase):
    def setUp(self):
        self.guard = self.enterContext(patch.object(win32, "panel_overlaps", return_value=True))
        self.session = TranslationSession(
            engine.AUTO, view_modes.DUAL, phase="run", region=(10, 10, 140, 94), live=True
        )
        self.flow = TranslationFlow(
            Mock(), self.session, Mock(), Mock(resizing=False), Mock(), Mock(), Mock()
        )
        self.flow.actions.current_translation.return_value = True
        self.frame = self.flow.surface.grab_source.return_value = Image.new("RGB", (130, 84))

    def test_live_scan_waits_then_resumes_once_without_user_intervention(self):
        flow = self.flow
        flow.scan(0)
        flow.surface.grab_source.assert_not_called()
        flow.workers.submit.assert_not_called()
        flow.root.after.assert_called_once_with(650, flow.scan, 0)
        self.guard.return_value = False
        _, callback, token = flow.root.after.call_args.args
        callback(token)
        flow.surface.grab_source.assert_called_once_with(self.session.region)
        flow.workers.submit.assert_called_once_with(0, self.frame, None, 0, engine.AUTO)

    def test_panel_moving_during_capture_discards_the_frame_before_ocr_or_cache_changes(self):
        flow = self.flow
        self.guard.side_effect = [False, True]
        self.session.cached = ("previous", ())
        self.session.original = "previous"
        flow.retry_at = 400
        flow.scan(0)
        self.assertEqual(self.guard.call_args_list, [call(self.session.region)] * 2)
        flow.surface.grab_source.assert_called_once()
        flow.workers.submit.assert_not_called()
        flow.root.after.assert_called_once_with(650, flow.scan, 0)
        self.assertFalse(self.session.busy)
        self.assertEqual(self.session.cached, ("previous", ()))
        self.assertEqual(self.session.original, "previous")
        self.assertIsNone(self.session.last)
        self.assertEqual(flow.retry_at, 400)

    def test_manual_translation_does_not_enumerate_windows(self):
        self.session.live = False
        self.flow.scan(0)
        self.guard.assert_not_called()
        self.flow.workers.submit.assert_called_once_with(0, self.frame, None, 0, engine.AUTO)

    def test_stale_paused_and_idle_scans_do_not_probe_or_rearm(self):
        self.flow.scan(-1)
        self.session.paused = True
        self.flow.scan(0)
        self.session.paused = False
        self.session.phase = "idle"
        self.session.region = None
        self.flow.scan(0)
        self.guard.assert_not_called()
        self.flow.root.after.assert_not_called()
        self.flow.surface.grab_source.assert_not_called()
