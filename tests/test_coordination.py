"""A coordinated action can share a predicate, depend on work, or require several results."""
from unittest import TestCase
from unittest.mock import patch

from skill_engine import cooperation
from skill_engine.retrieval import routing_profile
from test_cooperation import host, library


class Coordination(TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.service = host(self)
        self.names = ("email-drafter meeting-notes data-analyst fact-checker technical-writer content-writer "
                      "understand understand-chat understand-domain understand-onboard frontend-design "
                      "hatch-pet web-prototype web-design-guidelines ego-browser vue-router-best-practices "
                      "pinia rust-best-practices rust-review code-reviewer receiving-code-review vitest "
                      "pixijs-accessibility pixijs-scene-gif pixijs-performance digital-eguide editor "
                      "mcp-builder plugin-creator handoff pixijs-application pixijs-scene-text pixijs-ticker "
                      "debugger pixijs-blend-modes pixijs-filters project-planner content-creator "
                      "skill-discovery pixijs-color requesting-code-review").split()
        library(self.service.home, **{k: "# Guide\n" + k for k in self.names})

    def expect(self, query, *wanted, off=()):
        router = self.service.router()
        with patch.dict(router.state.rules, {k: "disabled" for k in off}):
            batch, omitted = cooperation._batch(router, query, None, (), True, "summary")
            self.assertEqual(omitted, 0)
            groups = [(status, [opt.skill.name for opt in options])
                      for _, (status, _, options) in batch if status != "none"]
            self.assertEqual(groups, [("blocked", []) if name in off else ("select", [name]) for name in wanted],
                             query)
            if not wanted:
                self.assertEqual(router.route(query, read=True)["decision"], "none")

    def both(self, query, first, second):
        for locked in ((), (first,), (second,), (first, second)):
            with self.subTest(text=query, off=locked):
                self.expect(query, first, second, off=locked)

    def test_recipients_and_domains_precede_the_verb(self):
        self.both("订餐系统缺两块。Vue Router 里给访客加导航守卫，Pinia 里另建一个购物车 store，保存折扣。",
                  "vue-router-best-practices", "pinia")
        self.both("服务端用 Rust 实现仓位校验逻辑，客户端现有的表单也请用 Vitest 补全边界测试。",
                  "rust-best-practices", "vitest")
        self.both("在 Clacky 中设计一个取件前端界面，还希望把我们的邮鸽打包成 Codex 桌面宠物。",
                  "frontend-design", "hatch-pet")
        self.both("从项目源码提取索赔领域的流程图，另写一份新人上手仓库的指南，说明本地环境。",
                  "understand-domain", "understand-onboard")

    def test_explicit_second_result_after_checking_an_artifact(self):
        self.both("Build a clickable HTML prototype of a clock in index.html. After that, audit the UI "
                  "against the Web Interface Guidelines and send a findings report.",
                  "web-prototype", "web-design-guidelines")
        self.expect("Build a clickable HTML prototype of a clock in index.html. Once done, verify that "
                    "the hands move when you click the button in the browser.", "web-prototype",
                    off=("web-prototype",))

    def test_one_predicate_can_request_a_pair_of_results(self):
        self.both("We need two launch deliverables, an API reference for developers and conversion copy "
                  "for the subscription landing page.", "technical-writer", "content-writer")
        self.both("We need both a short email to send to our contractors and meeting minutes from the morning call.",
                  "email-drafter", "meeting-notes")
        self.both("For our PixiJS 8 game, add screen reader labels and a logical tab order. "
                  "I'd also like an animated GIF that plays once when the race ends.",
                  "pixijs-accessibility", "pixijs-scene-gif")
        self.expect("Please draft a single email to Irene about the budget and the meeting minutes.",
                    "email-drafter")

    def test_an_analysis_can_be_an_input_or_a_required_deliverable(self):
        self.both("Draft an email to the office once you've used pandas to identify records with missing "
                  "addresses. I want the analysis too.", "data-analyst", "email-drafter")
        self.expect("Draft an email to the office based on the existing pandas analysis of rental prices.",
                    "email-drafter")
        self.expect("Draft an email to the office from our existing analysis. I need a short answer.",
                    "email-drafter")
        self.expect("Draft an email to the office from our existing analysis. I need a short answer.",
                    "email-drafter", off=("email-drafter",))

    def test_supplied_document_and_independent_operation_on_it(self):
        self.expect("Using the supplied API reference, write an email to the support desk.",
                    "email-drafter", off=("technical-writer",))
        self.both("Using the existing API reference, update its examples and write an email to the clients.",
                  "technical-writer", "email-drafter")
        self.both("Create a project plan for the museum based on the existing meeting minutes "
                  "and review the attached pull request.", "project-planner", "code-reviewer")
        self.both("重新整理已有的会议纪要，再根据已有的会议纪要制定项目计划和里程碑。",
                  "meeting-notes", "project-planner")
        self.expect("根据已有的会议纪要，制定新的项目计划和里程碑。", "project-planner", off=("meeting-notes",))
        self.expect("根据已有的会议纪要，制定新的项目计划和里程碑。", "project-planner", off=("project-planner",))

    def test_text_exercises_can_contain_artifact_names(self):
        for q in ("双页电子指南的页边距是 8 mm，增大一倍是多少？",
                  "I saw the phrase API reference on a poster. What does API stand for?",
                  "Please put the following two English expressions into one sentence: project plan, meeting minutes.",
                  "把下列句子译成英语：根据已有的会议纪要制定项目计划。",
                  "把这句改成疑问句：用 SQL 按月汇总收入并绘制柱状图。"):
            with self.subTest(task=q):
                self.expect(q)
        self.expect("Build a project plan for revising our API reference with milestones and owners.",
                    "project-planner")

    def test_typography_is_not_a_string_operation(self):
        self.expect("给《冬天的花》双页电子指南写一段排版批注，内页引语靠哪一侧、字形和署名如何安排？",
                    "digital-eguide")
        self.expect("请为《海上》这册双页电子指南写一段排版批注，确定封面位置和内页引语。",
                    "digital-eguide", off=("digital-eguide",))
        self.expect("把下面这四个字用空格隔开，别做其他操作：“电子指南”。")

    def test_feature_and_test_evidence_do_not_create_an_extra_offer(self):
        self.expect("A separate DeepSeek plugin for listing dataset descriptions, with its own manifest.",
                    "plugin-creator")
        self.expect("A separate DeepSeek plugin for listing dataset descriptions, with its own manifest.",
                    "plugin-creator", off=("plugin-creator",))
        self.expect("The fixes are ready. Arrange an independent code review of the finished changes and "
                    "give the reviewer the checklist and test evidence.", "requesting-code-review")
        self.expect("查一下本机有没有课程配套题库。另外把 PixiJS 的 CSS 颜色名转换成 RGBA 数组。",
                    "skill-discovery", "pixijs-color", off=("skill-discovery",))

    def test_native_topics_and_contrasting_work(self):
        self.expect("两本双页电子指南，每本四块，给十块钱，应该找零多少？")
        self.expect("I confuse complement and compliment. Can you suggest a good memory trick?")
        self.expect("Which mnemonic helps me remember the difference between principle and principal?")
        self.expect("Profile this PixiJS v8 dashboard and cut the memory use and frame drops.", "pixijs-performance")
        self.expect("Please review the attached pull request for correctness. Cite the lines where you'd "
                    "leave comments.", "code-reviewer")
        self.expect("The reviewer left comments on my pull request. Help me respond to that review feedback.",
                    "receiving-code-review")
