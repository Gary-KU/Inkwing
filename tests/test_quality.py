"""English local inference keeps metadata and prose distinct, without network access."""

from unittest import TestCase
from unittest.mock import Mock, call, patch

from crow_overlay_app.config import settings
from crow_overlay_app.translate import engine as tr
from crow_overlay_app.translate.quality import translate_english


class QualityTests(TestCase):
    def test_schedule_preserves_times_without_guessing_missing_or_conflicting_weekdays(
        self,
    ):
        convert = Mock(side_effect=AssertionError("no prose to translate"))
        for text, expected in (
            (
                "15 Jan 2027 (Fri) | 9:30 - 17:30",
                "2027年1月15日（周五） | 9:30 - 17:30",
            ),
            ("29 February 2024", "2024年2月29日"),
            (
                "Sunday, March 2nd, 2025 11:45 AM – 3:00 PM",
                "2025年3月2日（周日） 11:45 AM – 3:00 PM",
            ),
            ("📅 Sept. 1, 2026 (Mon.) · 08:00", "📅 2026年9月1日（周一） · 08:00"),
        ):
            with self.subTest(text=text):
                self.assertEqual(translate_english(text, convert), expected)

    def test_title_and_date_share_one_inference_batch_with_the_venue(self):
        convert = Mock(return_value="设计未来\n工程中心")
        text = (
            "North Labs (RND/Tech) Design the Future: Hands-on Workshop Series\n"
            "May 1, 2025 (Thu) | 09:30 - 16:30 | Engineering Centre"
        )
        self.assertEqual(
            translate_english(text, convert),
            "North Labs (RND/Tech) 设计未来：系列实战工作坊\n"
            "2025年5月1日（周四） | 09:30 - 16:30 | 工程中心",
        )
        convert.assert_called_once_with("Design the Future\nEngineering Centre")

    def test_empty_rows_and_full_labels_do_not_displace_the_following_text(self):
        convert = Mock(return_value="教学楼\n登记")
        text = "Hands-on seminars\n\n22 June 2028 | Classroom Building\nRegister"
        self.assertEqual(
            translate_english(text, convert),
            "实战研讨会\n\n2028年6月22日 | 教学楼\n登记",
        )
        convert.assert_called_once_with("Classroom Building\nRegister")

    def test_business_context_preserves_native_and_distinguishes_a_firm_from_boot(self):
        convert = Mock(return_value="创办AI 公司\nAI 创业公司的指南")
        text = "Start an AI-native company\nA playbook for an AI-native startup"
        self.assertEqual(
            translate_english(text, convert), "创办 AI 原生公司\nAI 原生创业公司的指南"
        )
        convert.assert_called_once_with(
            "Start an AI company\nA practical guide for an AI start-up company"
        )

    def test_workshop_vocabulary_depends_on_the_domain(self):
        convert = Mock(return_value="练习")
        translate_english("Master a complete playbook for prototyping with founders", convert)
        convert.assert_called_once_with("Learn all the steps in prototype design with founders")
        code = "Master the playbook for prototyping game assets"
        translate_english(code, convert)
        convert.assert_called_with(code)

    def test_avoids_ambiguous_technical_sports_and_non_schedule_text(self):
        for text in (
            "Update the football playbook for founders",
            "Use this playbook for launching and scaling servers.",
            "validate_startup(file_path);",
            "On system startup, open the AI startup dashboard",
            "Investors can see this dashboard on startup.",
            "https://example.org/founders/playbook",
            "The meeting scheduled for 1 June 2025 was postponed.",
            "31 Feb 2029",
            "Our AI-native company also uses AI.",
            "Sample (README) SAVE_FILE = 'news'",
        ):
            convert = Mock(return_value="未处理")
            with self.subTest(text=text):
                self.assertEqual(translate_english(text, convert), "未处理")
                convert.assert_called_once_with(text)

    def test_unexpected_worker_line_count_does_not_mix_locations(self):
        convert = Mock(side_effect=["合并行", "原始译文"])
        text = "12 Oct 2029 | East\n13 Oct 2029 | West"
        self.assertEqual(translate_english(text, convert), "原始译文")
        self.assertEqual(convert.call_args_list, [call("East\nWest"), call(text)])

    @patch.object(settings, "read_flag", return_value=True)
    def test_remote_choice_and_auto_fallback_receive_original_input(self, _read):
        offline = Mock()
        translator = tr.Translator(offline=offline)
        translator.cached = Mock(return_value="从网络取回")
        text = "24 Dec 2028 | Hall"
        self.assertEqual(translator.translate(text, "en", "zh-CN", tr.GOOGLE)[0], "从网络取回")
        offline.translate.assert_not_called()
        offline.translate.side_effect = tr.Unavailable("本机未能翻译")
        self.assertEqual(translator.translate(text, "en", "zh-CN", tr.AUTO)[0], "从网络取回")
        self.assertEqual(offline.translate.call_args.args[:2], ("Hall", "en_zh"))
        self.assertEqual(
            [entry.args[2] for entry in translator.cached.call_args_list], [text, text]
        )

    def test_local_only_preserves_cancellation_and_direction(self):
        offline = Mock()
        offline.translate.return_value = "Hall"
        translator = tr.Translator(offline=offline)
        with patch.object(translator, "_plan", side_effect=AssertionError("must stay local")):
            self.assertEqual(
                translator.translate("2025年5月1日 | 展厅", "auto", "en", tr.OFFLINE_PACK)[0],
                "Hall",
            )
            self.assertEqual(
                offline.translate.call_args.args[:2], ("2025年5月1日 | 展厅", "zh_en")
            )
            with self.assertRaises(InterruptedError):
                translator.translate(
                    "1 May 2025", "en", "zh-CN", tr.OFFLINE_PACK, lambda: False
                )
            self.assertEqual(offline.translate.call_count, 1)
