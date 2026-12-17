"""Regression tests for redundant Pillow rendering and short model deltas."""

import gc
import json
import threading
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from crow_overlay_app.code_reader import engine
from crow_overlay_app.ui.core.controls import Button
from crow_overlay_app.ui.core.theme import THEMES, tokens


class ButtonRenderTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        # Release any Tk / callback cycles on their owning thread before worker tests.
        gc.collect()

    def setUp(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        self.style = style = tokens(THEMES[0])
        root.configure(bg=style.bg)
        self.button = Button(
            root,
            "Alt + C",
            lambda: None,
            color=style.paper,
            ink=style.ink,
            hover=style.hover,
            dim=style.mute,
            theme=style,
        )
        self.button.configure(switch=True)
        self.paint = self.enterContext(patch.object(self.button, "paint", wraps=self.button.paint))

    def test_repeated_updates_preserve_photo_and_native_options(self):
        button = self.button
        photo = button.photo
        for _ in range(250):
            button.configure(
                text="Alt + C", switch=True, state="normal", fg=self.style.ink, theme=THEMES[0]
            )
        button.configure(cursor="crosshair", padx=7)
        self.assertEqual(str(button.cget("cursor")), "crosshair")
        self.assertEqual(button.cget("padx"), 7)
        button.configure(state="normal")
        self.assertEqual(str(button.cget("cursor")), "hand2")
        self.assertIs(button.photo, photo)
        self.paint.assert_not_called()

    def test_repaint_on_parent_theme_and_state_changes(self):
        button = self.button
        button.master.configure(bg=self.style.paper)
        button.configure(text=button.title)
        button.configure(theme=THEMES[1])
        button.configure(theme=tokens(THEMES[1]))
        button.configure(state="disabled")
        button.configure(state="disabled")
        self.assertEqual(str(button.cget("cursor")), "arrow")
        self.assertFalse(int(button.cget("takefocus")))
        button.configure(state="normal")
        button.configure(switch=False)
        self.assertEqual(self.paint.call_count, 5)
        button.change("over", True)
        button.configure(switch=False)
        self.assertEqual(self.paint.call_count, 6)


def _packet(**delta):
    return b"data: " + json.dumps({"choices": [{"delta": delta}]}).encode()


class StreamPreviewTests(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()
        self.done = threading.Event()
        self.previews = []
        self.lines = ["x"] * 24
        self.clock = self.enterContext(patch.object(engine.time, "monotonic", return_value=10.0))

    def read(self, packets, callback=None):
        response = SimpleNamespace(iter_lines=lambda chunk_size: iter(packets))
        return engine.stream_content(
            response, self.lines, callback or self.previews.append, self.cancel, self.done
        )

    def test_single_character_burst_has_bounded_scans_and_validated_final_preview(self):
        raw = json.dumps(
            {
                "language": "Python",
                "summary": "说明意图",
                "comments": [
                    {"line": i + 1, "text": f'第{i + 1}行测试注释，含引号 "首尾" 和符号 {{}}。'}
                    for i in range(8)
                ],
            },
            ensure_ascii=False,
        )
        packets = [_packet(content=char) for char in raw] + [b"data: [DONE]"]
        with patch.object(engine, "partial_json", wraps=engine.partial_json) as scan:
            self.assertEqual(self.read(packets), raw)
        self.assertLessEqual(scan.call_count, 10)
        self.assertLess(sum(len(call.args[0]) for call in scan.call_args_list), len(raw) * 2)
        self.assertEqual(self.previews[0]["summary"], "说明意图")
        self.assertEqual(self.previews[-1], engine._parse(raw, self.lines))
        self.assertEqual([len(item["comments"]) for item in self.previews], [0, 1, 8])

    def test_first_note_is_prompt_and_periodic_updates_resume(self):
        def packets():
            yield _packet(reasoning_content="private")
            yield _packet(content='{"language":"Python","summary":"两步","comments":[')
            self.assertEqual(len(self.previews), 1)
            yield _packet(content='{"line":1,"text":"读值"},')
            self.assertEqual(self.previews[-1]["comments"], {1: "读值"})
            yield _packet(content='{"line":2,"text":"转换"},')
            self.assertEqual(len(self.previews), 2)
            self.clock.return_value += 1
            yield _packet(content='{"line":3,"text":"返回"}]}')
            self.assertEqual(len(self.previews), 3)
            yield b"data: [DONE]"

        raw = self.read(packets())
        self.assertNotIn("private", raw)
        self.assertEqual(len(self.previews), 3)
        self.assertEqual(self.previews[-1], engine._parse(raw, self.lines))

    def test_fenced_output_flushes_on_eof_beyond_partial_limit(self):
        raw = json.dumps(
            {
                "language": "C",
                "summary": "长" * 120,
                "comments": [{"line": n, "text": "// 注释"} for n in range(1, 22)],
            }
        )
        fenced = "```json\n" + raw + "\n```"
        self.assertEqual(self.read([_packet(content=fenced)]), fenced)
        self.assertEqual(self.previews[-1], engine._parse(raw, self.lines))
        self.assertEqual(len(self.previews[-1]["comments"]), 21)

    def test_cancel_and_timeout_do_not_flush_deferred_comments(self):
        for stop in (self.cancel, self.done):
            with self.subTest(stop=stop):
                self.previews.clear()

                def packets():
                    yield _packet(content='{"language":"C","summary":"略","comments":[')
                    yield _packet(content='{"line":1,"text":"第一行"},')
                    yield _packet(content='{"line":2,"text":"第二行"}]}')
                    stop.set()  # EOF before the next scheduled preview.

                self.assertEqual(self.read(packets()), "")
                self.assertEqual(len(self.previews), 2)
                self.assertNotIn(2, self.previews[-1]["comments"])
                stop.clear()

    def test_cancellation_in_callback_stops_reading_packets(self):
        def packets():
            yield _packet(content='{"language":"Python","summary":"概括",')
            self.fail("The stream continued after cancellation")

        self.assertEqual(self.read(packets(), lambda preview: self.cancel.set()), "")

    def test_reasoning_only_and_oversized_stream(self):
        self.assertEqual(self.read([_packet(reasoning_content="private"), b"data: [DONE]"]), "")
        self.assertFalse(self.previews)
        with self.assertRaises(ValueError):
            self.read([b":" * 8_000_001])
