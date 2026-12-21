"""Run local glossary, recognition and automatic-policy regressions without networking."""

import re
from threading import Event
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch

from PIL import Image

from inkwing.config import settings
from inkwing.ocr.translation import _prose
from inkwing.translate import engine as tr
from inkwing.translate.glossary import State, Term
from inkwing.translate.workers import WorkerPool
from inkwing.translate.quality import technical_english, translate_english
from inkwing.translate.terms import TermIndex

ARTICLE = (
    "We measured GPU latency before the release. The new model reduced the cost "
    "of running the compiler tests. The repository stores all the patches, and the "
    "software can build each version on a separate server."
)


class GlossaryTranslationTests(TestCase):
    def setUp(self):
        self.index = TermIndex([
            Term("North"), Term("North Park", "北园"), Term("City Lab", "城市实验室"),
            Term("XR"), Term("雾城", "Mist City"), Term("LabTool"), Term("real-time", "实时"),
        ])
        self.local = Mock()
        self.client = tr.Translator(offline=self.local)
        self.client.cached = Mock(side_effect=AssertionError("unexpected network"))

    def translate(self, text, engine=tr.OFFLINE_PACK, index=None):
        return self.client.translate(text, "auto", "", engine, terms=index or self.index)

    def test_whole_title_uses_longest_match_and_venue_stays_local(self):
        self.assertEqual(self.translate("NORTH PARK!"), ("北园!", "本地词条"))
        self.assertEqual(self.translate("real‑time")[0], "实时")
        self.assertEqual(self.translate("雾城")[0], "Mist City")
        self.assertEqual(self.translate("20 Jan 2027 (Wed) | 9:30 - 17:00 | North Park")[0],
                         "2027年1月20日（周三） | 9:30 - 17:00 | 北园")
        self.local.translate.assert_not_called()
        self.client.cached.assert_not_called()

    def test_boundaries_and_literal_lookalikes_are_not_touched(self):
        for text in (
            "Northern", "north_park", "xr", "https://example.org/North",
            "North@test.dev", "North.py", "C:/North/file.txt", "[T2] North", "【Ｔ３】 North",
        ):
            self.assertIsNone(self.index.prepare(text, "zh-CN"), text)
        self.assertIsNone(self.index.prepare("North", "en"))
        self.assertIsNone(self.index.prepare("雾城", "zh-CN"))

    def test_prompt_matches_only_literal_terms_and_deduplicates(self):
        text = "Go to North Park; use LabTool V2.5 Pro 2401 and LabTool V2.5 Pro 2401. https://a.dev/City Lab"
        self.assertEqual(self.index.matched_terms(text, "zh-CN"), (
            ("North Park", "北园"), ("LabTool V2.5 Pro 2401", "LabTool V2.5 Pro 2401"),
        ))
        self.assertEqual(self.index.matched_terms("入驻雾城", "en"), (("雾城", "Mist City"),))

    def test_tag_reordering_duplicates_and_version(self):
        plan = self.index.prepare("Run LabTool V2.5 Pro 2401 at City Lab.", "zh-CN")
        self.assertEqual(plan.query, "Run [T1] at [T2].")
        self.assertEqual(plan.restore("在【Ｔ ２】运行[T1]。"), "在城市实验室运行 LabTool V2.5 Pro 2401。")
        for bad in ("[T2]", "[T1][T1]", "[T0][T2]", "[T1][T2][T3]"):
            with self.assertRaises(ValueError):
                plan.restore(bad)

    def test_ocr_and_custom_boundaries(self):
        self.assertEqual(self.translate("City Lab", tr.OCR_ONLY), ("City Lab", tr.OCR_ONLY))
        with self.assertRaises(tr.Unavailable):
            self.translate("City Lab", tr.CUSTOM)
        service = Mock(kind="LibreTranslate", url="http://localhost")
        with patch.object(tr.custom, "translate", return_value="已加入[T1]") as call:
            self.assertEqual(self.client.translate(
                "Joined City Lab", "en", "zh-CN", tr.CUSTOM, terms=self.index, service=service,
            ), ("已加入城市实验室", "LibreTranslate"))
        self.assertEqual(call.call_args.args[1], "Joined [T1]")
        self.local.translate.assert_not_called()

    def test_cached_slots_do_not_leak_old_targets_or_send_the_dictionary(self):
        self.client.cached.side_effect = None
        self.client.cached.return_value = "去[T1]"
        self.assertEqual(self.translate("Visit City Lab", tr.GOOGLE)[0], "去城市实验室")
        self.assertEqual(self.translate("Visit City Lab", tr.GOOGLE,
                                        TermIndex([Term("City Lab", "市实验室")]))[0], "去市实验室")
        self.client.cached.assert_called_once()
        self.assertEqual(self.client.cached.call_args.args[2], "Visit [T1]")

    def test_corrupt_slots_never_reach_the_ui_or_other_providers_in_fixed_modes(self):
        self.client.cached.side_effect = None
        self.client.cached.return_value = "[T1][T1]"
        with self.assertRaisesRegex(tr.Unavailable, "保留术语"):
            self.translate("Visit City Lab", tr.GOOGLE)
        self.local.translate.assert_not_called()
        self.local.translate.return_value = "漏译"
        with self.assertRaisesRegex(tr.Unavailable, "保留术语"):
            self.translate("Visit City Lab")
        self.assertEqual(self.local.translate.call_count, 2)
        self.client.cached.assert_called_once()

    def test_offline_decoder_retry_protects_terms_with_native_literals(self):
        def fake(text, *_):
            if "0x" in text:
                return "去" + re.search(r"0x[0-9A-F]+", text)[0]
            return "漏译"
        self.local.translate.side_effect = fake
        self.assertEqual(self.translate("Visit City Lab"), ("去城市实验室", "本机翻译"))

    def test_damaged_provider_segment_is_never_cached(self):
        client = tr.Translator()
        session = Mock()
        session.get.return_value = MagicMock()
        reply = session.get.return_value.__enter__.return_value
        reply.status_code = 200
        reply.json.side_effect = [[[["缺失"]]], [[["有效[T1]"]]]]
        with patch.object(client._transport, "session") as target:
            target.return_value.__enter__.return_value = session
            with self.assertRaises(tr.Unavailable):
                client.cached(tr.GOOGLE, "test", "Run [T1]", "en", "zh-CN")
            self.assertEqual(client.cached(tr.GOOGLE, "test", "Run [T1]", "en", "zh-CN"), "有效[T1]")

    def test_utf8_chunks_keep_slots_whole(self):
        text = "前" * 159 + "[T123]尾"
        parts = list(tr.chunks(text, 480))
        self.assertEqual("".join(parts), text)
        self.assertTrue(all(len(part.encode()) <= 480 for part in parts))
        self.assertIn("[T123]", parts[-1])


class TechnicalTests(TestCase):
    def setUp(self):
        self.local = Mock()
        self.local.translate.return_value = "离线"
        self.t = tr.Translator(offline=self.local)
        self.t.cached = Mock(return_value="在线")
        self.flags = {settings.OFFLINE_FIRST}
        self.enterContext(patch.object(settings, "read_flag", side_effect=self.flags.__contains__))

    def translate(self, text=ARTICLE, engine=tr.AUTO, **kw):
        return self.t.translate(text, "auto", "", engine, **kw)

    def test_policy_is_opt_in_and_does_not_override_fixed_modes(self):
        self.assertTrue(technical_english(ARTICLE))
        self.assertFalse(technical_english("The model runs on a GPU."))
        self.assertFalse(technical_english("We will be attending the annual workshop. " * 8))
        self.assertEqual(self.translate()[0], "离线")
        self.flags.add(settings.TECH_ONLINE)
        self.assertEqual(self.translate()[0], "在线")
        self.assertEqual(self.translate("Measure GPU latency")[0], "离线")
        self.assertEqual(self.translate("这是中文", technical=True)[0], "离线")
        self.assertEqual(self.translate(engine=tr.OFFLINE_PACK)[0], "离线")
        self.assertEqual(self.translate(engine=tr.OCR_ONLY)[0], ARTICLE)
        self.t.cached.assert_called_once()

    def test_exhausted_providers_fall_back_but_do_not_pin_local_result(self):
        self.flags.add(settings.TECH_ONLINE)
        self.t.cached.side_effect = tr.Unavailable(tr.RATE_LIMIT)
        self.assertEqual(self.translate(), ("离线", "本机翻译"))
        self.assertEqual(set(c.args[0] for c in self.t.cached.call_args_list),
                         {tr.GOOGLE, tr.MOZHI, tr.MEMORY})
        self.assertEqual(self.translate(), ("离线", "本机翻译"))
        self.t.cooldown.clear()
        self.t.cached.side_effect = None
        self.assertEqual(self.translate(), ("在线", tr.GOOGLE))

    def test_queued_selection_cannot_gain_network_permission_or_switch_terms(self):
        entered, release = Event(), Event()

        def read(image):
            entered.set()
            release.wait(3)
            return [((0, 0, 45, 17), "Vendor " + ARTICLE)]

        def translate(s, *_):
            return "\n".join("测试[T1]" if "[T1]" in part else "测试" for part in s.splitlines())

        self.local.translate.side_effect = translate
        with (
            patch("inkwing.translate.offline.installed", return_value=True),
            patch("inkwing.translate.offline.OfflineClient", return_value=self.local),
            patch("inkwing.translate.workers.tr.Translator", return_value=self.t),
        ):
            pool = WorkerPool(Mock(return_value=()), recognize=read)
        self.addCleanup(pool.close)
        self.addCleanup(release.set)
        pool.start()
        pool.set_glossary(State((), frozenset(), (Term("Vendor", "原词"),)))
        pool.submit(10, Image.new("RGB", (60, 24)), None, 1, tr.AUTO)
        self.assertTrue(entered.wait(2))
        pool.set_glossary(State((), frozenset(), (Term("Vendor", "新词"),)))
        self.flags.add(settings.TECH_ONLINE)
        release.set()
        self.assertIsNone(pool.results.get(timeout=2).text)
        self.assertIn("原词", pool.results.get(timeout=2).text)
        self.t.cached.assert_not_called()

    def test_cancel_during_web_attempt_does_not_start_the_local_worker(self):
        self.flags.add(settings.TECH_ONLINE)
        stopped = []
        def cancelled(*args):
            stopped.append(True)
            raise tr.Unavailable("连接超时")
        self.t.cached.side_effect = cancelled
        with self.assertRaises(InterruptedError):
            self.t.translate(ARTICLE, "en", "zh-CN", tr.AUTO, lambda: not stopped)
        self.local.translate.assert_not_called()

    def test_ocr_prose_only(self):
        self.assertEqual(_prose("| ran an experiment. | kept notes."), "I ran an experiment. I kept notes.")
        self.assertEqual(_prose("Later, so | compared"), "Later, so I compared")
        self.assertEqual(_prose("。 Results follow"), "• Results follow")
        for s in ("cat data | do stuff", "X | Y", "| used | free |", "Jan | 17:00", "a = x | y"):
            self.assertEqual(_prose(s), s)

    def test_sentence_batch_preserves_paragraphs_bullets_and_versions(self):
        convert = Mock(return_value="测试2.0\n通过7 / 8。\n保留99 %")
        self.assertEqual(translate_english(
            "Test v2.0. Passed 7/8.\n• Kept 99%.", convert, technical=True
        ), "测试2.0。通过7/8。\n• 保留99%。")
        convert.assert_called_once_with("Test v2.0.\nPassed 7/8.\nKept 99%.")
