"""Two requested products can share a predicate. Attached inputs do not become products."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from skill_engine import cooperation, intent, obligations, subtasks, task_model
from skill_engine.retrieval import norm, positive_request, routing_profile
from test_cooperation import host, library


class Complements(TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.s = host(self)
        names = ("data-analyst academic-researcher python-expert technical-writer project-planner "
                 "email-drafter meeting-notes decision-helper strategy-advisor content-writer "
                 "figma deploy-to-vercel finishing-a-development-branch understand-onboard understand "
                 "understand-dashboard handoff understand-diff code-reviewer receiving-code-review "
                 "requesting-code-review ux-designer using-git-worktrees ponytail-audit slidev "
                 "rust-port vercel-react-native-skills turborepo fullstack-developer "
                 "pixijs-scene-dom-container pixijs-scene-container pixijs-environments pixijs-events "
                 "swiftui-pro pnpm debugger").split()
        library(self.s.home, **{n: "# Help\n" + n for n in names})
        self.router = self.s.router()

    def check(self, query, *goals):
        for mask in range(1 << len(goals)):
            deny = {n: "disabled" for i, n in enumerate(goals) if mask & (1 << i)}
            with self.subTest(query=query, disabled=sorted(deny)), patch.dict(self.router.state.rules, deny):
                groups, omitted = cooperation._batch(self.router, query, None, (), True, "summary")
                self.assertEqual(omitted, 0)
                got = [(k, [v.skill.name for v in opts]) for _, (k, _, opts) in groups if k != "none"]
                self.assertEqual(got, [("blocked", []) if n in deny else ("select", [n]) for n in goals])

    def test_articles_share_one_request(self):
        self.check("I need a Python utility to count archive entries and a separate user guide for "
                   "the building's audio mixer.", "python-expert", "technical-writer")
        self.check("The library wants both a literature review of the attached papers and a "
                   "project schedule for its relocation.", "academic-researcher", "project-planner")
        self.check("For our release, I'd like an impact analysis of this diff and an onboarding guide "
                   "for two new developers in the repo.", "understand-diff", "understand-onboard")
        self.check("We need a new Git worktree for our template and a read-only audit of the "
                   "repository for redundant abstractions.", "using-git-worktrees", "ponytail-audit")

    def test_beneficiary_and_plural_request(self):
        self.check("请给社团做 Slidev 课件，再替财务组按签到明细统计各月出席率。", "slidev", "data-analyst")
        self.check("我想要一份新市场的渠道战略，也需要一封给老顾客的邮件。", "strategy-advisor", "email-drafter")
        self.check("我需要两份材料，昨天访谈的会议纪要，以及按租金和通勤偏好做的选址决策表。",
                   "meeting-notes", "decision-helper")
        self.check("请出一份基于报名明细的到场率分析，再给前台一份现场引导可用性测试方案。",
                   "data-analyst", "ux-designer")

    def test_nested_modifiers_and_explicit_outer_distribution(self):
        self.check("We would like both a Python script that trims subtitles and an email "
                   "to the theater about new screening dates.", "python-expert", "email-drafter")
        self.check("I need a SwiftUI login screen and a user manual for the conference microphone.",
                   "swiftui-pro", "technical-writer")
        self.check("请准备一个用于收集题目的 Python 脚本以及一份借阅机操作手册。",
                   "python-expert", "technical-writer")
        self.check("我需要一份门禁操作手册，也需要一个 SwiftUI 欢迎页面。", "technical-writer", "swiftui-pro")
        for t in ("I need a Python program that generates both a SQL query and a user manual.",
                  "Compare a Python script and an email to the vendor.",
                  "请编写一个应用用于生成一份报告以及一封给客户的邮件。"):
            self.assertFalse(list(obligations.complements(norm(t))))

    def test_independent_diagnosis_is_not_a_consistency_check(self):
        self.check("Update our pnpm workspace dependencies. The desktop app crashes at launch. "
                   "Trace the stack dump against the latest code, identify the cause and fix it.",
                   "pnpm", "debugger")

    def test_qualified_relative_ends_before_a_parallel_artifact(self):
        self.assertTrue(list(obligations.complements(norm(
            "I need a Python utility that groups books by shelf and a project schedule for the launch."))))
        self.check("I need a Python utility that groups books by shelf and a project "
                   "schedule for the new branch with milestones.", "python-expert", "project-planner")
        self.assertFalse(list(obligations.complements(norm(
            "I need a tool that generates a technical manual and a Python utility."))))
        self.assertFalse(list(obligations.complements(norm(
            "We need a tool that sorts accounts by date and a column."))))

    def test_independent_operations(self):
        self.check("Pull design assets from the Figma node for the app team, and put the completed "
                   "docs branch on a Vercel preview for QA.", "figma", "deploy-to-vercel")
        self.check("Open the viewer for our existing repository knowledge graph and write a separate "
                   "handoff file for the next session.", "understand-dashboard", "handoff")
        self.check("Generate an architecture graph of the codebase for interns and separately port "
                   "my C lexer to Rust.", "understand", "rust-port")

    def test_inputs_outputs_and_examples(self):
        self.check("Mira reads a user guide on Monday and again after two days. What day is that?")
        self.check("A library loans the installation manual for one week. How many days is that?")
        self.check("Lee has a Python script and a book in a bag. How many items are mentioned?")
        self.check("把这句话改成书面语：我在周五看完了用户手册。")
        self.check("Use a Python script and a SQL query as examples in a user guide for our CLI.",
                   "technical-writer")
        self.check("Write a Python script that generates a monthly expense report and a CSV file.",
                   "python-expert")
        self.check("The product needs a form and a table. Build a working web app with an API "
                   "and a database in this repo.", "fullstack-developer")
        self.check("请把这句话改成书面语：我想要一份渠道战略，也需要一封客户邮件。")
        self.check("Rewrite this instruction politely: I want both a SQL query and a Python script.")
        self.check("Translate 'I need a project schedule and a literature review' into French.")
        self.check("把「整理会议纪要，以及用 SQL 查询周转率」里的以及换个说法。")

    def test_local_followups_are_not_independent_permissions(self):
        self.check("Put an HTML form over the PixiJS canvas. It should follow its scene node on zoom.",
                   "pixijs-scene-dom-container")
        self.check("PixiJS 中把表盘和数字放到一个容器里旋转，同时还能调指针在子节点里的层级。",
                   "pixijs-scene-container")
        self.check("I want an independent code review before merging. Arrange the review against "
                   "the ticket and send the reviewer the base and head commits.", "requesting-code-review")
        self.check("我需要两份文件，一份是这个合并请求的代码评审意见，另一份是客户邮件。",
                   "code-reviewer", "email-drafter")
        self.check("请判断收到的代码评审意见是否合理，再决定要不要采纳。", "receiving-code-review")
        self.check("两件独立的任务，仓库里要修复 Turborepo 任务缓存，Expo 客户端要优化 React Native "
                   "列表的滑动性能。", "turborepo", "vercel-react-native-skills")

    def test_implementation_requirements_survive_without_becoming_actions(self):
        q = positive_request(norm("Create a magazine-style HTML slide deck. It must support touch gestures."))
        self.assertIn("keyboard", intent.signals(q))
        self.assertNotIn("kebab-case", intent.signals("请给网页原型起草交付要求。作品如何命名？"))
        self.assertIn("kebab-case", intent.signals("把单页原型按作品名称命名。"))

    def test_text_scope_follows_the_operation_not_a_disconnected_label(self):
        q = norm('把标记为“活动”的组件复制到新项目。请把这行字换成位图字体显示。')
        self.assertFalse(intent.literal(q))
        self.assertTrue(intent.literal(norm('通知上有“活动”这两个字。请把这行字换成英文。')))
        self.assertTrue(intent.literal(norm('Translate the following sentence: port this code to Rust.')))
        self.assertFalse(intent.literal(norm('Translate the Java parser into Rust. Another task: draft an email.')))
        self.assertIn("debugger", intent.evidence("find the root cause using this stack dump"))

    def test_auxiliary_votes_can_only_propose_a_cut(self):
        vote = task_model.Vote("data-analyst", .56, "other", .11)
        scores = {"data-analyst": .61, "other": .5}
        index = SimpleNamespace(role_vote=lambda _: vote, action_scores=lambda _: scores)
        skills = [SimpleNamespace(name=n) for n in ("data-analyst", "other")]
        router = SimpleNamespace(catalog=SimpleNamespace(skills=skills),
                                 semantic=index, _targets=lambda q: (set(), set()))
        q = norm("Please compare turnover across the regional teams.")
        self.assertEqual(subtasks._targets(subtasks._Probe(router), q), {"data-analyst"})
        self.assertFalse(subtasks._targets(subtasks._Probe(router),
                         norm("Prepare the attachments, including a sample data table.")))
        self.assertFalse(router._targets(q)[1])
        router.catalog.dynamic = {"group": [(skills[0], "edition")]}
        self.assertFalse(subtasks._targets(subtasks._Probe(router), q))
        router.catalog.dynamic = {}
        scores["other"] = .64
        self.assertFalse(subtasks._targets(subtasks._Probe(router), q))
        scores["other"] = .5
        vote = task_model.Vote("data-analyst", .56, "other", .48)
        self.assertFalse(subtasks._targets(subtasks._Probe(router), q))
        vote = task_model.Vote("data-analyst", .56, "other", .11)
        self.assertFalse(subtasks._targets(subtasks._Probe(router), norm("Only give a table of comparisons.")))
        skills.pop(0)
        self.assertFalse(subtasks._targets(subtasks._Probe(router), q))

    def test_reviewers_report_is_the_input_even_if_semantics_recovers_the_response_task(self):
        for text in ("审查人说现有逻辑可以直接删除", "评审者指出这里会重复计费",
                     "Our reviewer says the cache is unnecessary"):
            self.assertTrue(obligations.premise(norm(text)), text)
        self.assertFalse(obligations.premise(norm("审查人员管理模块的改动")))
        proposal = "审查人说这段检查可以移除"
        request = proposal + "。先比较修改前后两条路径，核实评审意见是否成立并回复。"
        vote = task_model.Vote("receiving-code-review", .74, "other", .15)
        index = SimpleNamespace(role_vote=lambda _: vote, action_scores=lambda _: {vote.name: .7})
        router = SimpleNamespace(catalog=self.router.catalog, semantic=index,
                                 _targets=lambda q: (set(), {"code-reviewer"} if q == proposal else set()))
        self.assertEqual(len(subtasks.split(router, request)), 1)
