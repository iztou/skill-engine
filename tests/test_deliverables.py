"""A requested product has a recipient. A feature, source or sample command need not."""
from pathlib import Path
import csv
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from skill_engine import cooperation, intent, obligations, subtasks, variants
from skill_engine.retrieval import norm, positive_request, routing_profile
from skill_engine.task_model import Vote
from test_cooperation import host, library


class Deliverables(TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.s = host(self)
        corpus = Path(__file__).with_name("quality") / "deliverables.tsv"
        with corpus.open(encoding="utf-8") as stream:
            self.examples = list(csv.reader(stream, delimiter="\t", quoting=csv.QUOTE_NONE))
        names = {n for _, a, b, _ in self.examples for n in (a, b)}
        names.update("vite understand-diff understand code-reviewer using-git-worktrees "
                     "handoff content-writer frontend-design pixijs-core-concepts".split())
        library(self.s.home, **{k: "# Help\n" + k for k in sorted(names)})
        self.router = self.s.router()

    def check(self, query, *expected):
        for mask in range(1 << len(expected)):
            disabled = {n: "disabled" for i, n in enumerate(expected) if mask & (1 << i)}
            with self.subTest(text=query, mask=mask), patch.dict(self.router.state.rules, disabled):
                groups, excess = cooperation._batch(self.router, query, None, (), True, "summary")
                self.assertEqual(excess, 0)
                actual = [(status, [opt.skill.name for opt in opts])
                          for _, (status, _, opts) in groups if status != "none"]
                self.assertEqual(actual, [("blocked", []) if n in disabled else ("select", [n])
                                          for n in expected])
                if not expected:
                    self.assertEqual(self.router.route(query, read=True)["decision"], "none")

    def test_independent_requests(self):
        for kind, a, b, text in self.examples:
            if kind == "derived":
                self.check(text, a, b)

    def test_prototype_subject_vs_separate_design_work(self):
        prototype = "Build a clickable web prototype of our customer journey in index.html."
        self.check(prototype, "web-prototype")
        self.check("Create a single-file HTML prototype for the cancellation flow in index.html.",
                   "web-prototype")
        self.check("Sketch the sign-up flow for the other team.", "ux-designer")
        self.check(prototype + " Separately, sketch the sign-up flow for the other team.",
                   "web-prototype", "ux-designer")
        self.check("Sketch the user journey for our other team. Then build a web prototype "
                   "in index.html for the booking flow.", "ux-designer", "web-prototype")

    def test_single_request(self):
        for kind, a, _, text in self.examples:
            if kind in ("ready", "behavior"):
                self.check(text, a)

    def test_material(self):
        for kind, _, _, text in self.examples:
            if kind == "mention":
                self.check(text)
        self.check("Change this command into a polite request: Create a Python script plus a SQL query.")
        self.check("下面是原话，判断用了哪种语气：视觉组要做 PixiJS 动画，另请起草一封邮件。")

    def test_disjoint_subjects_and_choices(self):
        self.check("I need a Python script to count defective items. Our team also needs a SQL query "
                   "to report defects by region.", "python-expert", "data-analyst")
        self.check("请写个 Python 解析器，另请按月份用 SQL 统计新增订单。", "python-expert", "data-analyst")
        for query in ("Provide either a Python script or a SQL query, choose one.",
                      "我想在 Python 脚本和 SQL 查询中二选一，给我一个就够。"):
            groups, _ = cooperation._batch(self.router, query, None, (), True, "summary")
            self.assertLessEqual(len(groups), 1)

    def test_specific_review_and_generic_implementation_are_separate(self):
        review = "同事建议让 Rust 连接池持有借用的参数。评审附上的代码，按严重程度列出风险。"
        request = "用 Rust 写一个连接池，给出连接失效的返回值和错误类型。"
        vote = Vote("rust-best-practices", .36, "rust-review", .28)
        with patch("skill_engine.task_model.assess", return_value=vote):
            with patch.dict(self.router.state.rules, {"rust-best-practices": "disabled"}):
                self.check(review, "rust-review")
                self.assertEqual(self.router.route(request)["decision"], "blocked")
            with patch.dict(self.router.state.rules, {"rust-review": "disabled"}):
                self.assertEqual(self.router.route(review)["decision"], "blocked")
        with patch("skill_engine.task_model.assess", return_value=Vote("debugger", .36, "rust-review", .28)):
            with patch.dict(self.router.state.rules, {"debugger": "disabled"}):
                self.assertEqual(self.router.route(review)["decision"], "blocked")

    def test_verifying_an_assessment_vs_an_independent_claim(self):
        task = "代码评审建议把校验放到写库之后。请对着现有代码核实这条意见是否合理，先别采纳。"
        self.check(task + "请对照原始资料核实结果，用一句话总结差异。", "receiving-code-review")
        self.check(task + "另请核实这条新闻是否属实，给出来源。", "receiving-code-review", "fact-checker")

    def test_shared_question_tracks_its_referent(self):
        query = ("研发组要写个 Python 脚本，统计组需要一条 SQL 查询。"
                 "分两行标明前者的脚本文件路径，后者的数据库表名。")
        self.check(query, "python-expert", "data-analyst")
        left, right = subtasks.split(self.router, query)
        self.assertIn("脚本文件路径", left.text)
        self.assertNotIn("表名", left.text)
        self.assertIn("表名", right.text)
        self.assertNotIn("脚本文件路径", right.text)
        a, b = obligations.attach("first job", norm("second job. List the latter's directory and the former's file name."))
        self.assertIn("file name", a)
        self.assertNotIn("directory", a)
        self.assertIn("directory", b)
        self.assertNotIn("file name", b)
        for note in ("前者不要执行，后者的目录照旧。", "请删除前者的文件，输出后者的路径。",
                     "前者的文件路径还没定。", "前者的文档用 $other-guide，后者的目录名照旧。"):
            self.assertEqual(obligations.attach("A", "B。" + note), ("A", "B。" + note))

    def test_location_changes_menu_order_only(self):
        entries = [{"variant": {"intents": [name]}} for name in ("warp", "qwenwork", "soloent")]
        self.assertEqual(variants._menu_preference(entries, [0, 1, 2], "新建技能。主说明文件路径"), {2})
        self.assertEqual(variants._menu_preference(entries, [0, 1], "新建技能。主说明文件路径"), set())
        self.assertEqual(variants._menu_preference(entries, [0, 1, 2], "新建技能"), set())

    def test_questions_do_not_truncate_the_object(self):
        for question in ("需不需要", "需要不需要", "要不要", "用不用"):
            self.assertIn("index.html", positive_request(norm(question + "把原型保存到 index.html？")))
            self.check("这一步" + question + "写 Python 脚本？", "python-expert")
        self.check("改得更礼貌一点：要不要帮我写 Python 脚本？")
        self.check("请不要写 Python 脚本，另请用 SQL 查询本月订单。", "data-analyst")
        self.assertNotIn("python", positive_request(norm("不用不用写 Python 脚本。")))
        self.assertNotIn("python", positive_request(norm("先不要写 Python 脚本。")))

    def test_path_dots_cannot_end_a_denial(self):
        self.check("不要改 ./src/store.ts 里的 Pinia 数据。请写一封邮件。", "email-drafter")
        self.check("Don't open demo.html in the browser. Draft an email to the supplier.", "email-drafter")
        self.check("先不要看 release.v1.rs 里的 Rust 代码。请用 SQL 查询订单。", "data-analyst")

    def test_generic_attributes_in_another_sentence_cannot_force_a_version(self):
        self.assertNotIn("kebab-case", intent.signal_positions("交付一个网页原型。请说明命名与图片要求。"))
        self.assertIn("kebab-case", intent.signal_positions("请按作品名称命名这个网页原型。"))

    def test_asking_if_an_extra_artifact_is_required_is_not_ordering_both_versions(self):
        group = [(SimpleNamespace(name="kit", variant={"intents": [key]}), key)
                 for key in ("kebab-case", "index.html")]
        router = SimpleNamespace(catalog=SimpleNamespace(dynamic={"kit": group},
                                                        implementation_id=lambda item: item[1]))

        def targets(q):
            return [t.implementation for t in subtasks._implementations(router, q, {"kit"})]

        self.assertFalse(targets("原型按作品名命名，列出交稿步骤、要不要在项目根目录再留一份首页。"))
        self.assertFalse(targets("Use kebab-case and clarify whether index.html is required."))
        self.assertEqual(targets("各做一份，用 kebab-case 和 index.html，说明是否需要附图。"),
                         ["kebab-case", "index.html"])
        self.assertEqual(targets("Create both kebab-case and index.html versions and say whether to sign."),
                         ["kebab-case", "index.html"])
