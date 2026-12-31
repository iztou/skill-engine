"""New request shapes exercise both routing protocols with an isolated policy."""
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
import unittest

from skill_engine import Router, Skill, State, cooperation
from skill_engine.retrieval import routing_profile
from skill_engine.task_model import Vote, NATIVE
from test_cooperation import host, library


class Semantic:
    def __init__(self, role, neighboring):
        self.role = role
        self.neighboring = neighboring
        self.calls = 0

    def role_vote(self, text):
        self.calls += 1
        return Vote(self.role, .38, self.neighboring, .11)

    def similarities(self, skills, text):
        return {s.id: .51 if s.name == self.neighboring else .39 for s in skills}

    def action_scores(self, text):
        return {self.role: .52, self.neighboring: .42}


class LocalRole(unittest.TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.roles = Semantic("material-check", "document-template")
        self.catalog = SimpleNamespace(skills=[Skill(n, n) for n in (self.roles.role, self.roles.neighboring)])

    def test_auxiliary_disagreement_can_prevent_substitution(self):
        query = "Check whether the book binding has dried evenly."
        router = Router(self.catalog, lambda s: State("disabled" if s.id == self.roles.role else "on_demand"),
                        semantic=self.roles)
        result = router.route(query, read=True, evidence={})
        self.assertEqual(result["decision"], "blocked")
        self.assertFalse(result["matches"])
        self.assertNotIn("document", result)
        for suffix in (" The cost is $12.", " The form displays $amount."):
            with self.subTest(suffix=suffix):
                self.assertEqual(router.route(query + suffix, evidence={})["decision"], "blocked")
        self.assertEqual(router.route("Use $document-template to check the paper.")["decision"], "select")

    def test_absence_of_support_does_not_grant_access(self):
        self.roles.action_scores = lambda t: {"material-check": .1, "document-template": .2}
        router = Router(self.catalog, semantic=self.roles)
        self.assertEqual(router.route("Check the book binding.")["decision"], "none")
        self.roles.role = NATIVE
        self.assertEqual(router.route("Check the number of letters in this word.")["decision"], "none")

    def test_no_model_dependent_change_to_other_profiles(self):
        router = Router(self.catalog, semantic=self.roles)
        for profile in ("stable", "candidate"):
            with routing_profile(profile):
                router.route("Check the thickness of the paper.")
        self.assertEqual(self.roles.calls, 0)

    def test_weak_semantic_neighbor_needs_independent_support(self):
        q = "Check whether the book binding has dried evenly."
        self.roles.role_vote = lambda t: Vote(self.roles.role, .13, NATIVE, .10)
        router = Router(self.catalog, semantic=self.roles)
        self.assertEqual(router.route(q)["decision"], "none")
        self.roles.action_scores = lambda t: {"material-check": .10, "document-template": .55}
        self.assertEqual(router.route(q)["decision"], "select")
        # A future local skill outside the example set retains normal retrieval.
        self.roles.action_scores = lambda t: {"material-check": .58, "other": .44}
        self.assertEqual(router.route(q)["decision"], "select")
        self.assertEqual(router.route("$document-template " + q)["decision"], "select")

    def test_weak_neighbors_cannot_promote_a_third_role(self):
        q = "Check how the paper has dried."
        self.roles.role_vote = lambda t: Vote("something-else", .32, self.roles.role, .27)
        router = Router(self.catalog, lambda s: State("disabled" if s.id == self.roles.role else "on_demand"),
                        semantic=self.roles)
        self.assertEqual(router.route(q)["decision"], "blocked")
        self.roles.role_vote = lambda t: Vote(self.roles.neighboring, .30, self.roles.role, .13)
        self.roles.action_scores = lambda t: {self.roles.role: .58, self.roles.neighboring: .42}
        self.assertEqual(router.route(q)["decision"], "none")
        self.assertEqual(router.route("Use $document-template for the cover.")["decision"], "select")

    def test_action_matters_within_one_domain(self):
        from skill_engine.intent import minimum
        for name, relevant, unrelated in (
            ("receiving-code-review", "请逐条回应审查人的意见", "请审查改动并列出你的意见"),
            ("executing-plans", "carry out the approved plan", "draft a plan with checkpoints"),
            ("executing-plans", "follow our written plan", "write an implementation plan my team can follow"),
            ("executing-plans", "执行现有实施计划", "请制定一份新人能执行的开发计划"),
            ("rust-review", "review my rust code", "implement a rust parser"),
        ):
            self.assertGreater(minimum(name, unrelated), minimum(name, relevant))


class Outcomes(unittest.TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.service = host(self)
        names = ("digital-eguide", "visualization-expert", "meeting-notes", "project-planner", "handoff",
                 "code-reviewer", "receiving-code-review", "requesting-code-review", "email-drafter",
                 "pnpm", "understand-diff", "vue-testing-best-practices", "vitest", "pinia",
                 "vue-router-best-practices", "vueuse-functions", "nuxt", "using-git-worktrees", "rust-port",
                 "tsdown", "slidev", "decision-helper", "unocss", "manage-skills", "ego-browser",
                 "technical-writer", "web-prototype", "content-writer", "react", "deep-research", "content-creator",
                 "data-analyst", "dispatching-parallel-agents")
        library(self.service.home, **{n: "Local " + n for n in names})

    def expect(self, text, *names):
        groups = cooperation.offer(self.service, text, can_choose=True, record=False)["groups"]
        actual = [tuple(item["skill"] for item in g["candidates"]) for g in groups if g["candidates"]]
        self.assertEqual(actual, [(n,) for n in names], text)

    def test_product_operations_instead_of_incidental_subject(self):
        cases = (
            ("使用 defineStore 管理访客草稿，离开时用 action 清理。", "pinia"),
            ("用 useDocumentVisibility 控制 useIntervalFn 的轮询开关。", "vueuse-functions"),
            ("Make useFetch reuse the SSR result for this Nitro page.", "nuxt"),
            ("Test a v-model component by mounting a stub parent and asserting emitted changes.", "vue-testing-best-practices"),
            ("Configure the package workspace to apply patchedDependencies to every subproject.", "pnpm"),
            ("请在浏览器里打开统计面板，点开最近七天的筛选器后截一张图。", "ego-browser"),
            ("Review the latest patch for unsafe casts, with line numbers.", "code-reviewer"),
            ("安排一名独立审查人复核已完成的代码提交。", "requesting-code-review"),
        )
        for query, name in cases:
            with self.subTest(query=query):
                self.expect(query, name)
                work = self.service.workspace
                work.change("sample", work.snapshot("sample")["revision"], changes={name:"disabled"})
                answer = cooperation.offer(self.service, query, can_choose=True, record=False)
                self.assertEqual((answer["decision"], answer["bytes"]), ("blocked", 0))
                self.assertFalse(any(g["candidates"] for g in answer["groups"]))
                work.change("sample", work.snapshot("sample")["revision"], changes={name:"inherit"})

    def test_operations_joined_by_a_shared_location_or_an_implied_verb(self):
        for text, names in (
            ("先从临时分支开一个 Git 工作树，在里面把我们的 C++ 解码器移植到 Rust。",
             ("using-git-worktrees","rust-port")),
            ("用 defineStore 管购物车草稿。再给路由加离开守卫，避免未结账就退出。",
             ("pinia", "vue-router-best-practices")),
            ("Choose between three studios using a weighted decision matrix. For the winner, "
             "prepare a project plan with dependencies.", ("decision-helper","project-planner")),
            ("Bundle a TS utility library with Rolldown, including type declarations. "
             "Also build a Markdown talk with v-click for the launch.", ("tsdown", "slidev")),
            ("Research urban composting policies in three countries using official sources. "
             "Then write a short blog post with tips for tenants.", ("deep-research", "content-creator")),
        ):
            with self.subTest(names=names):
                self.expect(text, *names)

    def test_container_is_not_a_second_deliverable(self):
        self.expect("双页电子指南中要展示人口分布。选哪一种图表便于比较四分位数和离群点？", "visualization-expert")
        self.expect("先做一份双页电子指南，另请为问卷结果选择一种合适的数据可视化图表。",
                    "digital-eguide", "visualization-expert")
        self.expect("一本双页电子指南厚 8 毫米，装进 48 毫米高的盒子最多能放几本？")
        self.expect("How many minutes are left if I board at 3:05 and get off at 3:26?")
        self.expect("Prepare meeting minutes from the board discussion, with owners and next steps.", "meeting-notes")

    def test_language_as_constraint(self):
        self.expect("Create a self-contained HTML prototype with a lowercase hyphenated filename.", "web-prototype")
        self.expect("Convert this string to lowercase: CREATE A SELF-CONTAINED HTML PROTOTYPE")
        self.expect("已有双页电子指南，右起阅读时封面在哪边？给一个简短的排版意见。", "digital-eguide")

    def test_restatement_is_not_permission_to_create_an_artifact(self):
        for prefix in ("Echo: ", "Please just repeat: ", "Only retype: ", "Please translate into French: "):
            self.expect(prefix + "Create an HTML prototype with a lowercase filename.")

    def test_real_deliverables_with_language_and_quantity_constraints(self):
        self.expect("Draft a client email that sounds more professional.", "email-drafter")
        self.expect("Can you write an email that sounds less harsh?", "email-drafter")
        self.expect("请起草一封感谢信，写得委婉一点。", "email-drafter")
        self.expect("用 SQL 分析数据集，统计金额在 100 元到 500 元的订单有多少笔。", "data-analyst")
        self.expect("Use pandas to quantify the difference in stock levels. "
                    "Also have two agents research the unrelated imports in parallel.",
                    "data-analyst", "dispatching-parallel-agents")

    def test_alternative_inside_a_clause_does_not_join_unrelated_tasks(self):
        self.expect("Choose between two frameworks with a weighted decision matrix. "
                    "For the winner, build a project schedule with milestones.", "decision-helper", "project-planner")
        self.expect("Draft an email for the committee. How many minutes are in three hours?", "email-drafter")

    def test_heading_has_no_bearing_on_the_following_outcome(self):
        self.expect("Write a customer apology email. A different project also needs this: "
                    "Build a standalone HTML prototype with a lowercase filename.", "email-drafter", "web-prototype")
        self.expect("另一个小组有不同的任务，请另外处理：审查这次代码改动，列出风险和行号。", "code-reviewer")

    def test_meeting_shorthand_in_lexical_mode(self):
        self.expect("请把会上速记归成决定和责任人。", "meeting-notes")
        self.expect("会议速记是几个字？")


class DesktopStartup(unittest.TestCase):
    def test_connect_prepares_the_index_without_routing(self):
        from unittest.mock import Mock
        from skill_engine import desktop_session
        from skill_engine.semantic import SemanticIndex
        service = host(self)
        service.source = "desktop"
        service.agent = "codex"
        service.project = service.home.parent
        service.index = Mock(spec=SemanticIndex)
        before = service.workspace.events.page()["total"]
        for session in ("alpha", "beta"):
            desktop_session.connect(service, session)
        self.assertEqual(service.index.prepare.call_count, 2)
        self.assertEqual(service.workspace.events.page()["total"], before)
        service.index.similarities.assert_not_called()


@unittest.skipUnless(find_spec("numpy"), "optional numerical dependency")
class ModelTests(unittest.TestCase):
    def test_packaged_model_validates_and_does_not_contain_examples(self):
        import numpy as np
        from skill_engine import rulebook, task_model
        data = rulebook.load("roles")
        model = task_model.Model(data, np)
        self.assertNotIn("skill-discovery", model.labels)
        self.assertIn(NATIVE, model.labels)
        for edit in (dict(encoder="unknown"), dict(features=["example sentence"]), dict(coefficients=""),
                     dict(scale=float("inf")), dict(idf=[]), dict(labels=[NATIVE, NATIVE])):
            with self.assertRaises(ValueError):
                task_model.Model(dict(data, **edit), np)

    @unittest.skipUnless((Path(__file__).resolve().parents[1] / ".models/mini").is_dir()
                         and find_spec("onnxruntime") and find_spec("tokenizers"), "optional local model")
    def test_query_embedding_reuse_ends_with_the_request(self):
        from skill_engine.semantic import SemanticIndex, vector_scope
        index = SemanticIndex(Path(__file__).resolve().parents[1] / ".models/mini")
        index.prepare(lambda: None)
        self.assertEqual(index.encoded, 0)
        index.prepare(lambda: SimpleNamespace(catalog=SimpleNamespace(skills=[])))
        self.assertIsNotNone(index.action_vectors)
        count = index.encoded
        index.prepare(lambda: self.fail("index is already warm"))
        self.assertEqual(index.encoded, count)
        encode = index._encode
        calls = []
        index._encode = lambda strings: calls.append(len(strings)) or encode(strings)
        with vector_scope():
            self.assertEqual(index.role_vote("check a quote"), index.role_vote("check a quote"))
            with vector_scope():
                index.role_vote("check a quote")
        self.assertEqual(calls, [1])
        index.role_vote("check a quote")
        self.assertEqual(calls, [1, 1])
