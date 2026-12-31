"""Public request-boundary checks for next. No local catalog, model, or event log."""
import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from skill_engine.core import Router, Skill, State
from skill_engine.hooks import Context, format_hook


class RequestBoundaries(unittest.TestCase):
    def setUp(self):
        profile = patch.dict(os.environ, SKILL_ENGINE_PROFILE="next")
        profile.start()
        self.addCleanup(profile.stop)
        names = ("code-reviewer", "meeting-notes", "email-drafter", "rust-port",
                 "rust-best-practices", "rivet-check", "gauge-check")
        catalog = SimpleNamespace(skills=tuple(Skill("local:" + n, n, "Example " + n) for n in names))
        self.router = Router(catalog, lambda s: State("disabled" if s.name == "gauge-check" else "on_demand"))
        self.requests = []
        self.context = Context(SimpleNamespace(call=self.lookup), mode="summary")

    def lookup(self, action, params):
        self.requests.append((action, params["query"]))
        return self.router.route(params["query"])

    def selected(self, query, name):
        result = self.router.route(query)
        self.assertEqual((result["decision"], result.get("selected")), ("select", name))

    def test_questionnaire_data_does_not_start_another_lookup(self):
        for receipt in ([{"questionItemId": "plan", "answer": "是，帮我审查代码"}],
                        {"type": "request_user_input_response", "answer": "帮我写邮件"}):
            with self.subTest(receipt=receipt):
                message = {"prompt": json.dumps(receipt, ensure_ascii=False)}
                self.assertEqual(format_hook(self.context, message, "codex"), "")
                self.assertEqual(self.requests, [])

    def test_tool_continuation_in_responses_is_not_a_task(self):
        body = {"input": [{"role": "user", "content": "请整理会议纪要"},
                          {"type": "function_call_output", "output": "请帮我审查代码"}]}
        self.assertEqual(self.context.transform("/v1/responses", body), body)
        self.assertEqual(self.requests, [])

    def test_multiple_receipts_before_real_followup(self):
        reply = '<user_confirmation>整理会议纪要</user_confirmation>\n'
        output = '<command_output status="ok">帮我写一封邮件</command_output>\n'
        task = "请帮我审查这个 PR"
        result = format_hook(self.context, {"prompt": reply + output + task}, "generic")
        self.assertEqual(self.requests, [("route", task)])
        self.assertEqual(json.loads(result).get("skill"), "code-reviewer")

    def test_filter_preserves_control_input_even_when_lookup_skipped(self):
        receipt = '<tool_result>写一封邮件</tool_result>\n'
        self.assertEqual(format_hook(self.context, {"prompt": receipt}, "filter"), receipt)
        self.assertEqual(self.requests, [])

    def test_filter_keeps_receipt_but_routes_only_followup(self):
        receipt = '<request_user_input_response>写一封邮件</request_user_input_response>\n'
        task = "请把例会录音整理成会议纪要"
        output = format_hook(self.context, {"input": receipt + task}, "filter")
        self.assertEqual(self.requests, [("route", task)])
        self.assertTrue(output.startswith(receipt + task))
        self.assertIn('skill="meeting-notes"', output)

    def test_cancelled_subject_before_or_after_live_request(self):
        for query in ("先跳过会议纪要，帮我审查这个 PR", "帮我审查这个 PR，会议纪要先不做"):
            with self.subTest(query=query):
                self.selected(query, "code-reviewer")

    def test_trailing_cancellation_stands_alone(self):
        for query in ("这周的会议纪要先不做了", "代码审查暂时不需要"):
            with self.subTest(query=query):
                self.assertEqual(self.router.route(query)["decision"], "none")

    def test_domain_words_in_text_for_translation(self):
        for query in ("将“把这个模块移植到 Rust”译成葡萄牙语", "把“帮我写一封邮件”翻译成德文"):
            with self.subTest(query=query):
                self.assertEqual(self.router.route(query)["decision"], "none")

    def test_translation_does_not_discard_an_independent_request(self):
        self.selected("把“代码审查”翻译成英文。另外，请给客户起草一封退款邮件。", "email-drafter")

    def test_translation_to_programming_language_is_real_work(self):
        for query in ("将现有的 Go 解析器移植到 Rust", "Translate the C parser into idiomatic Rust"):
            with self.subTest(query=query):
                self.selected(query, "rust-port")

    def test_name_in_a_quote_is_not_an_invocation(self):
        self.assertEqual(self.router.route("日志里出现了“rivet-check”，这个词是什么意思？")["decision"], "none")

    def test_direct_name_and_policy(self):
        for query in ("$rivet-check", "请用 rivet-check 处理这一组样品"):
            with self.subTest(query=query):
                self.selected(query, "rivet-check")
        self.assertEqual(self.router.route("$gauge-check")["decision"], "blocked")


if __name__ == "__main__":
    unittest.main()
