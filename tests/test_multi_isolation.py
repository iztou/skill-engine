"""Independent multi-task checks. Only disposable catalogs and synthetic prompts."""

import json
import os
import unittest
from unittest.mock import patch

import quality_v2
import test_choice_isolation as isolated
import test_cooperation as demo
from skill_engine import cooperation


DUAL = "把 Grok Bot 助手迁移到 OpenBot，同时把 Hermes Agent 导入到 OpenBot"
PAIR = "Use coating-check for the front, then use foil-check for the back."
OPTIONS = ("Use coating-check or foil-check for the front, "
           "then use veneer-check or grain-check for the back.")


def items(reply):
    return [c for group in reply["groups"] for c in group["candidates"]]


class SameFamily(unittest.TestCase):
    setUp = isolated.ChoiceIsolation.setUp
    post = isolated.ChoiceIsolation.post
    fixture = isolated.ChoiceIsolation.fixture
    register = isolated.ChoiceIsolation.register

    def test_a_question_about_export_details_is_not_a_choice_between_exporters(self):
        for prompt in (
            "请同时把 Grok Bot 和 Hermes Agent 迁到 OpenBot。每一份导出后放在哪个文件夹？",
            "Export both Grok Bot and Hermes Agent to OpenBot. Which file holds each schedule?",
        ):
            with self.subTest(prompt=prompt):
                reply = cooperation.offer(self.live,prompt,can_choose=True)
                self.assertEqual([g["decision"] for g in reply["groups"]], ["select","select"])
                self.assertCountEqual([c["label"] for c in items(reply)], [isolated.GROK,isolated.HERMES])

    def test_detail_clauses_do_not_expand_explicit_scope(self):
        from types import SimpleNamespace
        from skill_engine.subtasks import _implementations
        versions = [(SimpleNamespace(name="exporter",variant={"intents":[name]}),)
                    for name in ("onecloud","twocloud","oldcloud")]
        catalog = SimpleNamespace(dynamic={"a":versions},implementation_id=lambda c:c[0].variant["intents"][0])
        router = SimpleNamespace(catalog=catalog)
        for detail, expected in [
            ("前者的默认路径在哪里，后者能兼容 oldcloud 包吗？", ["onecloud","twocloud"]),
            ("另外为 oldcloud 也生成一个包。", ["onecloud","twocloud","oldcloud"]),
        ]:
            request="为 onecloud 与 twocloud 分别制作导出包。"+detail
            with self.subTest(detail=detail):
                tasks=_implementations(router,request,{"exporter"})
                self.assertEqual([task.implementation for task in tasks],expected)

    def test_distinct_implementations_with_shared_or_repeated_predicates(self):
        for prompt in (
            DUAL,
            "分别把 Grok Bot 和 Hermes Agent 迁移到 OpenBot",
            "请迁移 Grok Bot 到 OpenBot，再迁 Hermes Agent。",
            "请迁移 Grok Bot 到 OpenBot，Hermes Agent 也一样。",
            "Migrate Grok Bot and Hermes Agent to OpenBot.",
            "Migrate Grok Bot to OpenBot, and Hermes Agent too.",
            "Migrate Grok Bot to OpenBot, then import Hermes Agent into OpenBot.",
        ):
            with self.subTest(prompt=prompt):
                response = cooperation.offer(self.live, prompt, can_choose=True, record=False)
                groups = response["groups"]
                self.assertEqual([g["id"] for g in groups], ["t1", "t2"])
                self.assertEqual([g["decision"] for g in groups], ["select", "select"])
                self.assertEqual([len(g["candidates"]) for g in groups], [1, 1])
                choices = items(response)
                self.assertEqual({c["label"] for c in choices}, {isolated.GROK, isolated.HERMES})
                self.assertEqual(len({c["reference"] for c in choices}), 2)
                for body in ("# Export Grok Bot", "# Export Hermes Agent"):
                    self.assertEqual(response["context"].count(body), 1)
        self.assertEqual(self.live.workspace.events.page()["total"], 0)

    def test_repeat_same_target_does_not_deliver_a_second_copy(self):
        for prompt in (
            "把 Grok Bot 迁移到 OpenBot，再把 Grok Bot 助手迁移到 OpenBot。",
            "Migrate Grok Bot to OpenBot, then import Grok Bot into OpenBot.",
        ):
            with self.subTest(prompt=prompt):
                response = cooperation.offer(self.live, prompt, can_choose=True)
                self.assertEqual([c["label"] for c in items(response)], [isolated.GROK])
                self.assertEqual(response["context"].count("# Export Grok Bot"), 1)
                self.assertNotIn("# Export Hermes Agent", response["context"])
        stats = self.live.workspace.events.stats()["cooperation"]
        self.assertEqual((stats["requests"], stats["selected"]), (2, 2))

    def test_or_stays_a_single_choice_in_either_language(self):
        for prompt in ("把 Grok Bot 或 Hermes Agent 迁移到 OpenBot",
                       "Migrate either Grok Bot or Hermes Agent to OpenBot."):
            with self.subTest(prompt=prompt):
                answer = cooperation.offer(self.live, prompt, can_choose=True)
                self.assertEqual([g["decision"] for g in answer["groups"]], ["ambiguous"])
                self.assertEqual({c["label"] for c in items(answer)}, {isolated.GROK, isolated.HERMES})
                self.assertNotIn("# Export", answer["context"])

    def test_stale_implementation_does_not_suppress_or_replace_the_healthy_task(self):
        self.guide.write_bytes(self.original + b"\nUNAPPROVED TEXT")
        reply = cooperation.offer(self.live, DUAL, can_choose=True)
        self.assertCountEqual([g["decision"] for g in reply["groups"]], ["blocked", "select"])
        blocked = next(g for g in reply["groups"] if g["decision"] == "blocked")
        self.assertEqual(blocked["candidates"], [])
        self.assertEqual(blocked["summary_bytes"], 0)
        self.assertEqual([c["label"] for c in items(reply)], [isolated.HERMES])
        self.assertEqual(reply["context"].count("# Export Hermes Agent"), 1)
        self.assertNotIn("# Export Grok Bot", reply["context"])
        self.assertNotIn("UNAPPROVED TEXT", json.dumps(reply))
        stats = self.live.workspace.events.stats()["cooperation"]
        self.assertEqual((stats["requests"], stats["tasks"], stats["blocked"], stats["selected"]),
                         (1, 2, 1, 1))


class MultiHost(unittest.TestCase):
    def setUp(self):
        self.s = demo.host(self)
        home = self.s.home
        self.enterContext(patch.dict(os.environ, HOME=str(home), CODEX_HOME=str(home / ".codex")))
        self.s.project = home
        demo.library(home, **{"grain-check": "# Fourth\nGRAIN PRIVATE BODY"})
        self.events = self.s.workspace.events

    def ask(self, task, **options):
        return cooperation.offer(self.s, task, can_choose=True, **options)

    def test_adjacent_independent_questions_keep_two_targets(self):
        for query in (
            "两份质检资料。coating-check 怎么核验涂层？foil-check 需要哪些材料？",
            "How should I use coating-check? What does foil-check require?",
        ):
            with self.subTest(query=query):
                reply=self.ask(query)
                self.assertEqual([g["decision"] for g in reply["groups"]],["select","select"])
                self.assertEqual([i["skill"] for i in items(reply)],["coating-check","foil-check"])

    def one_event(self):
        page = self.events.page()
        self.assertEqual(page["total"], 1)
        event = page["items"][0]["cooperation"]
        stats = self.events.stats()["cooperation"]
        for key, count in stats.items():
            self.assertEqual(event[key], count, key)
        return event

    def alternatives(self):
        response = self.ask(OPTIONS)
        groups = response["groups"]
        self.assertEqual([g["decision"] for g in groups], ["ambiguous", "ambiguous"])
        self.assertEqual(
            [{c["skill"] for c in g["candidates"]} for g in groups],
            [{"coating-check", "foil-check"}, {"veneer-check", "grain-check"}],
        )
        self.assertEqual(len({c["reference"] for c in items(response)}), 4)
        self.assertNotIn("PRIVATE BODY", response["context"])
        return response

    def test_two_independent_choices_can_both_be_declined(self):
        response = self.alternatives()
        for g in response["groups"]:
            cooperation.decline(self.s, g["candidates"][0]["reference"])
            for c in g["candidates"]:
                with self.assertRaises(PermissionError):
                    cooperation.choose(self.s, c["reference"])
        event = self.one_event()
        self.assertEqual((event["requests"], event["tasks"], event["selected"]), (1, 2, 0))
        self.assertEqual((event["returned_bytes"], event["extra_bytes"], event["read_count"]), (0, 0, 0))
        self.assertEqual(event["summary_bytes"], len(response["context"].encode()))
        for g in event["groups"]:
            self.assertTrue(all(c["status"] == "declined" for c in g["candidates"]))

    def test_selecting_one_candidate_in_each_group_does_not_consume_the_other_group(self):
        response = self.alternatives()
        read = 0
        for g in reversed(response["groups"]):
            candidate, sibling = g["candidates"]
            chosen = cooperation.choose(self.s, candidate["reference"])
            self.assertEqual(chosen["task"], g["id"])
            self.assertEqual(chosen["skill"], candidate["skill"])
            self.assertEqual(chosen["context"].count("PRIVATE BODY"), 1)
            read += len(chosen["context"].encode())
            self.assertEqual(chosen["remaining"], 12_000 - read)
            with self.assertRaises(PermissionError):
                cooperation.choose(self.s, sibling["reference"])
        event = self.one_event()
        self.assertEqual((event["tasks"], event["selected"], event["read_count"]), (2, 2, 2))
        self.assertEqual(event["extra_bytes"], read)

    def test_invalidated_reference_does_not_revoke_the_other_subtask(self):
        first, second = self.alternatives()["groups"]
        stale = first["candidates"][0]
        healthy = second["candidates"][0]
        guide = self.s.home / "skills" / stale["skill"] / "SKILL.md"
        guide.write_text(guide.read_text() + "\nUNAPPROVED TEXT")
        with self.assertRaises(PermissionError):
            cooperation.choose(self.s, stale["reference"])
        result = cooperation.choose(self.s, healthy["reference"])
        self.assertEqual(result["skill"], healthy["skill"])
        self.assertIn("PRIVATE BODY", result["context"])
        self.assertNotIn("UNAPPROVED TEXT", result["context"])
        event = self.one_event()
        self.assertEqual((event["selected"], event["read_count"]), (1, 1))

    def test_one_request_with_four_definite_targets(self):
        response = self.ask("Run coating-check for A, then run foil-check for B, "
                            "then run veneer-check for C, then run grain-check for D.")
        targets = {"coating-check", "foil-check", "veneer-check", "grain-check"}
        self.assertEqual({c["skill"] for c in items(response)}, targets)
        self.assertEqual([g["decision"] for g in response["groups"]], ["select"] * 4)
        self.assertEqual(response["context"].count("PRIVATE BODY"), 4)
        event = self.one_event()
        self.assertEqual((event["requests"], event["tasks"], event["selected"]), (1, 4, 4))
        self.assertEqual(event["initial_bytes"], len(response["context"].encode()))
        self.assertLessEqual(event["initial_bytes"], 6000)
        self.assertEqual(event["verified_bytes"], 0)

    def test_policy_denial_does_not_cancel_the_second_task_or_offer_the_disabled_target(self):
        self.s.workspace.change("sample", 0, changes={"coating-check": "disabled"})
        answer = self.ask(PAIR)
        self.assertCountEqual([g["decision"] for g in answer["groups"]], ["blocked", "select"])
        self.assertEqual([c["skill"] for c in items(answer)], ["foil-check"])
        self.assertNotIn("COATING PRIVATE", answer["context"])
        self.assertIn("FOIL PRIVATE", answer["context"])
        blocked = next(g for g in answer["groups"] if g["decision"] == "blocked")
        self.assertFalse(blocked["candidates"])
        self.assertEqual(blocked["summary_bytes"], 0)

    def test_unrelated_plain_text_work_gets_no_suggestions(self):
        text = "Please translate the phrase 'good morning' into French."
        answer = self.ask(text)
        self.assertEqual(answer["decision"], "none")
        self.assertFalse(items(answer))
        self.assertFalse(answer["context"])
        for g in answer["groups"]:
            self.assertEqual(g["summary_bytes"], 0)

    def install_long_guides(self):
        pages = {}
        for name in ("coating-check", "foil-check"):
            pages[name] = [
                f"# Part {i}\nBEGIN-{name}-{i} " + ("样品🎨" * 175) + f" END-{name}-{i}"
                for i in range(1, 9)
            ]
        demo.library(self.s.home, **{name: "\n\n".join(parts) for name, parts in pages.items()})
        return pages

    def assert_intact(self, text, pages, delivered):
        self.assertEqual(text.count("<skill-engine-context "), text.count("</skill-engine-context>"))
        self.assertNotIn("\ufffd", text)
        for name, parts in pages.items():
            for i, body in enumerate(parts, 1):
                expected = int(i in delivered.get(name, ()))
                self.assertEqual(text.count(f"BEGIN-{name}-{i} "), expected)
                self.assertEqual(text.count(f" END-{name}-{i}"), expected)
                self.assertEqual(text.count(body), expected)

    def test_long_guides_share_both_byte_budgets_and_report_only_complete_parts(self):
        pages = self.install_long_guides()
        reply = self.ask(PAIR)
        groups = reply["groups"]
        self.assertEqual(len(groups), 2)
        initial = len(reply["context"].encode())
        self.assertEqual(reply["bytes"], initial)
        self.assertLessEqual(initial, 6_000)
        observed, refs = {}, {}
        for g in groups:
            self.assertTrue(g.get("limited") or g.get("status") == "budget")
            candidate, = g["candidates"]
            name = candidate["skill"]
            self.assertEqual(g["part_count"], len(pages[name]))
            refs[name] = candidate["reference"]
            self.assertIn(refs[name], reply["context"])
            observed[name] = set(g["parts"])
        self.assertEqual(set(refs), set(pages))
        self.assert_intact(reply["context"], pages, observed)
        spent = count = 0
        limited = set()
        for i in range(1, 9):
            for name, ref in refs.items():
                if i in observed[name]:
                    continue
                answer = cooperation.choose(self.s, ref, part=str(i))
                actual = len(answer["context"].encode())
                self.assertEqual(answer["bytes"], actual)
                spent += actual
                self.assertEqual(answer["remaining"], 12_000 - spent)
                self.assertLessEqual(spent, 12_000)
                if answer["status"] == "budget":
                    self.assertEqual((actual, answer["parts"]), (0, []))
                    limited.add(name)
                    continue
                self.assertEqual(answer["parts"], [i])
                self.assert_intact(answer["context"], pages, {name: [i]})
                count += 1
                duplicate = cooperation.choose(self.s, ref, part=str(i))
                self.assertEqual((duplicate["status"], duplicate["remaining"]), ("duplicate", 12_000 - spent))
        self.assertEqual(limited, set(pages))
        self.assertGreater(count, 1)
        event = self.one_event()
        self.assertEqual((event["initial_bytes"], event["extra_bytes"], event["read_count"]),
                         (initial, spent, count))
        self.assertGreater(event["budget_limited"], 0)

    def test_index_only_delivery_retains_a_working_reference_for_each_task(self):
        pages = self.install_long_guides()
        reply = self.ask(PAIR, budget=1400)
        self.assertLessEqual(len(reply["context"].encode()), 1400)
        self.assertEqual(len(reply["groups"]), 2)
        self.assert_intact(reply["context"], pages, {})
        for g in reply["groups"]:
            self.assertTrue(g.get("limited") or g.get("status") == "budget")
            self.assertEqual(g["parts"], [])
            choice, = g["candidates"]
            ref = choice["reference"]
            self.assertTrue(ref)
            self.assertIn(ref, reply["context"])
            answer = cooperation.choose(self.s, ref, part="start")
            self.assertTrue(answer["parts"])
            self.assert_intact(answer["context"], pages, {choice["skill"]: answer["parts"]})

    def test_release_replays_really_read_index_only_targets(self):
        names = ("coating-check", "foil-check")
        # A guide page plus its frame exceeds half of the initial shared budget.
        body = "# One\n" + "长" * 930 + "\n# Two\n" + "长" * 930
        demo.library(self.s.home, **{name: body for name in names})
        row = dict(group="multi", targets=[dict(skill=name) for name in names])
        probe = quality_v2.replay(self.s, PAIR, cooperation, row["targets"])
        for trace in (probe, probe["first"]):
            self.assertTrue(quality_v2.evaluate(row, trace)["complete"])
            self.assertTrue(any(g.get("index_only") for g in trace["groups"]))
            self.assertTrue(all(g["parts"] for g in trace["groups"]))
            self.assertGreater(trace["read_bytes"], 0)
            self.assertLessEqual(trace["read_bytes"], 12_000)
            self.assertNotIn("长", json.dumps(trace, ensure_ascii=False))
        self.assertEqual(self.events.page()["total"], 0)
