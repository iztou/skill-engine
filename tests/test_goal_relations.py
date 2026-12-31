"""Behavioral contrasts across the negotiated host, the direct route and policy filters."""

import unittest
from unittest.mock import patch

from skill_engine import cooperation
from skill_engine.retrieval import norm, positive_request, routing_profile
from test_cooperation import host, library


class GoalRelations(unittest.TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.s = host(self)
        names = (
            "fact-checker deep-research academic-researcher python-expert email-drafter "
            "brainstorming handoff meeting-notes project-planner technical-writer debugger "
            "code-reviewer rust-review plugin-creator writing-plans executing-plans "
            "pinia turborepo pixijs-scene-dom-container pixijs-scene-sprite pixijs-scene-text "
            "pixijs-scene-graphics pixijs-assets vercel-react-view-transitions vercel-react-best-practices "
            "figma vue vue-best-practices test-driven-development pnpm systematic-debugging "
            "fullstack-developer visualization-expert sprint-planner understand-explain"
            " vue-router-best-practices vite vitest pixijs-scene-gif pixijs-events data-analyst"
            " rust-port ego-browser writing-skills dispatching-parallel-agents understand understand-chat"
            " requesting-code-review vercel-composition-patterns editor pixijs-scene-container"
        )
        library(self.s.home, **{name: "# Use\nBODY-" + name for name in names.split()})

    def disable(self, skill):
        work = self.s.workspace
        work.change("sample", work.snapshot("sample")["revision"], changes={skill: "disabled"})

    def offer(self, text, *expected, **kwargs):
        response = cooperation.offer(self.s, text, can_choose=True, record=False, **kwargs)
        groups = [tuple(c["skill"] for c in g["candidates"]) or (g["decision"],)
                  for g in response["groups"] if g["decision"] != "none"]
        self.assertEqual(groups, [(name,) for name in expected], text)
        if not expected or expected == ("blocked",):
            self.assertFalse(response["context"])
        return response

    def test_sourcing_evidence_is_part_of_the_claim(self):
        questions = (
            "Fact-check the claim that all deserts are hot. Find credible sources and explain the verdict.",
            "核实这个说法是否属实。请查阅多个公开来源，引用原文来说明理由。",
            "Can you verify the claim that coffee beans are nuts? Gather primary sources for your answer.",
        )
        self.disable("fact-checker")
        for q in questions:
            with self.subTest(q=q):
                self.offer(q, "blocked")
                self.assertEqual(self.s.router().route(q, read=True)["decision"], "blocked")

    def test_restricted_parent_cannot_be_replaced_by_an_allowed_step(self):
        text = "Fact-check the claim that seals are fish. Find reliable sources to support your verdict."
        with patch("skill_engine.shortlist.describe", side_effect=AssertionError("unexpected read")):
            self.offer(text, "blocked", allow=["deep-research"])
        self.offer(text, "fact-checker")
        self.disable("fact-checker")
        self.offer(text + " Separately, write an email to the exhibit designer.", "blocked", "email-drafter")
        self.offer("Draft an email to the exhibit designer. " + text, "email-drafter", "blocked")

    def test_research_report_on_a_different_topic_is_independent(self):
        self.disable("fact-checker")
        self.offer("Fact-check the rumor about the rain gauge. Separately, prepare a deep research report "
                   "on wind farms using multiple sources.", "blocked", "deep-research")

    def test_part_of_product_does_not_become_a_second_job(self):
        self.disable("plugin-creator")
        self.offer("在千问工作台开发一个工单插件。售后工单需要逐级审批，中途退出要能恢复。"
                   "这些功能各自独立就够了吗？给我一句设计建议，说明状态该如何保存。", "blocked")
        self.offer("帮我在 ZCode 创建插件。另一个项目需要头脑风暴，帮忙发散几个产品创意。",
                   "blocked", "brainstorming")

    def test_indirect_requests_have_their_own_output(self):
        self.offer("Write a Python script to read the meter. The other deliverable is a developer guide "
                   "for the billing API with example requests.", "python-expert", "technical-writer")
        self.offer("Prepare a literature review of kite flight with academic citations. "
                   "I also need an email to the harbor asking for permission.", "academic-researcher", "email-drafter")
        self.offer("Review our Rust changes for memory issues. A second deliverable for the club is "
                   "a working React and Node app backed by SQLite.", "rust-review", "fullstack-developer")

    def test_two_outcomes_with_shared_context_or_short_connector(self):
        self.offer("控制台有两件事。给 Pinia 的商品 store 新增动作，再去 Turborepo 配置构建缓存。",
                   "pinia", "turborepo")
        self.offer("同一个 PixiJS v8 游戏要补两个控件。用 DOMContainer 嵌入搜索框，再用九宫格精灵做可伸缩的按钮。",
                   "pixijs-scene-dom-container", "pixijs-scene-sprite")
        self.offer("我想把导出模块的流程理清，帮我逐段讲透 computePrice 函数的逻辑。"
                   "周五的迭代会也帮我准备一下，按团队容量和故事点制定冲刺计划。",
                   "understand-explain", "sprint-planner")

    def test_one_negated_detail_does_not_swallow_the_next_job(self):
        text = "新店开业怎么吸引邻居，先做头脑风暴，先别下结论。去年的客流人数也帮我做张图，突出周末高峰。"
        self.offer(text, "brainstorming", "visualization-expert")
        self.disable("brainstorming")
        self.offer(text, "blocked", "visualization-expert")

    def test_completed_setup_is_context_for_the_actual_task(self):
        text = ("I already have an implementation plan in docs/build.md. "
                "Pick up that plan in a new session and execute the first batch.")
        self.offer(text, "executing-plans")
        self.disable("executing-plans")
        self.offer(text, "blocked")

    def test_incidental_class_labels_are_not_technical_requests(self):
        for topic in ("Python", "Figma", "Vue", "Pinia"):
            for text in (f"The {topic} workshop meets in room 301. Signs say 300 to 304 upstairs. "
                         f"Which way should I go for {topic}?",
                         f"今天{topic}课在北楼，散打课在南楼。我要去上{topic}课，应该去哪一栋？"):
                with self.subTest(text=text):
                    self.assertFalse(positive_request(norm(text)))
                    self.offer(text)
                    self.assertEqual(self.s.router().route(text)["decision"], "none")

    def test_class_context_cannot_cancel_an_actual_commission(self):
        self.offer("For my Python class, write a Python function to merge two queues.", "python-expert")
        self.offer("The Figma course meets in hall B. Separately, write a Python script to track attendance.",
                   "python-expert")
        self.offer("我们 Python 课的作业是写 Python 脚本抓取日志里的时间，请给出实现。", "python-expert")

    def test_background_word_can_be_used_as_an_actual_parameter(self):
        self.offer("Write a Python script to allocate classrooms to each course by enrollment.",
                   "python-expert")
        self.offer("Figuring out seating for our Figma class in room 15. Write an email to the instructor "
                   "requesting more chairs.", "email-drafter")

    def test_reply_form_is_not_its_own_brainstorming_request(self):
        q = "想做个 ZCode 插件用来核销预约，请先规划插件清单。给我一句设计建议。"
        self.disable("plugin-creator")
        self.offer(q, "blocked")

    def test_examples_and_fixtures_are_not_requests_to_edit_them(self):
        for query, role in (
            ("Add Vitest unit tests for the sorter. Use the output of the previous Rust port as a fixture.",
             "vitest"),
            ("给 Vue Router 的离开页面前加上导航守卫，取已有 Pinia store 的状态来判断是否保存。", "vue-router-best-practices"),
            ("用 PixiJS 的 GifSprite 播放两遍。用现有的 BitmapText 计数器检查播放次数。", "pixijs-scene-gif"),
            ("Write an API reference for the image service. Review the examples against the merged patch.",
             "technical-writer"),
        ):
            with self.subTest(query=query):
                self.offer(query, role)
                self.disable(role)
                self.offer(query, "blocked")

    def test_word_problem_with_a_technical_noun_is_still_a_word_problem(self):
        for query in (
            "Each PixiJS GifSprite plays a cycle of five frames three times. How many frames appear in all?",
            "The meeting minutes list five attendees. Three left early. How many stayed?",
            "数据可视化课一共四组，每组七个人。全班共有几个人？",
            "投影上列了三篇文献综述，每篇署名两个人，没有重名。一共有几位作者？",
        ):
            with self.subTest(query=query):
                self.assertFalse(positive_request(norm(query)))
                self.offer(query)
        self.offer("Use a SQL query to count how many orders have three or more returns.", "data-analyst")

    def test_reusing_an_input_and_producing_another_output(self):
        self.offer("Write a Python script to parse the report. Check it against the expected output. "
                   "I also need an email to the author.", "python-expert", "email-drafter")
        self.offer("Write an API reference for the new route. Separately, review this code patch.",
                   "technical-writer", "code-reviewer")

    def test_product_parameters_and_explicit_alternatives_stay_together(self):
        self.offer("Write a Python script to export a meeting agenda. Use a comma or a tab as a delimiter.",
                   "python-expert")
        answer = cooperation.offer(self.s, "Use $coating-check or $foil-check for this material.",
                                   can_choose=True, record=False)
        self.assertEqual([g["decision"] for g in answer["groups"]], ["ambiguous"])
        self.offer("Use $coating-check and then $foil-check for this material.", "coating-check", "foil-check")

    def test_response_style_is_attached_to_its_own_result(self):
        self.disable("python-expert")
        for suffix in ("Keep your answer to three lines, in the style of an email.",
                       "Use the format of a meeting summary for your answer.",
                       "回复请尽量短，按邮件格式写两句。", "请对照样本核实结果，用一句话总结差异。"):
            with self.subTest(suffix=suffix):
                self.offer("Write a Python script to scan the directory. " + suffix, "blocked")
        self.offer("Write a Python script to scan the directory. Then write a short email to our client "
                   "reporting the number of files.", "blocked", "email-drafter")

    def test_only_language_question_owns_unquoted_material(self):
        for q in ("Which word comes after the first word of the following request? Write a Python function.",
                  "下面这条指令的最后一个汉字是什么？请帮我起草邮件。",
                  "Which letter starts this sentence? Deploy the app with Vite."):
            with self.subTest(q=q):
                self.offer(q)
        self.offer("Write a Python function that finds the last letter in each sentence.", "python-expert")

    def test_a_quantity_in_a_command_is_not_an_arithmetic_question(self):
        self.offer("这几篇论文都用了一个指标，请比较几份期刊论文的研究方法。", "academic-researcher")
        self.offer("给 Pinia store 写好一个合并几条记录的 action 和一个 getter。", "pinia")

    def test_business_object_and_method_are_distinct_from_text_edits(self):
        self.offer("给这个 Rust 排版引擎做一次代码审查，重点看借用和生命周期。", "rust-review")
        self.offer("Configure the Vite proxy for requests to our preview build.", "vite")

    def test_an_existing_artifact_is_an_argument_to_the_verb(self):
        self.offer("A reference implementation plan was written. Execute that plan in a fresh session.",
                   "executing-plans")
        self.offer("规格已经评审完了，把它拆解成可以分步执行的实现计划，标好测试和文件。", "writing-plans")
        self.offer("Query the existing code knowledge graph to find who calls calculateTax.", "understand-chat")
        self.offer("写一个 Python 程序处理上传文件。也帮我审查已有的 Rust 代码。", "python-expert", "rust-review")

    def test_a_second_task_can_use_the_output_of_the_first(self):
        self.disable("fact-checker")
        self.offer("核实这个说法是否属实。根据核查结论，替我起草一封邮件给作者。",
                   "blocked", "email-drafter")
        self.offer("核实这个说法是否属实。找一手资料验证。另写一封邮件给编辑。",
                   "blocked", "email-drafter")
        self.offer("Write a reply to the manager. Take minutes from the meeting transcript.",
                   "email-drafter", "meeting-notes")

    def test_the_object_of_a_check_must_belong_to_its_parent(self):
        self.offer("Write a Python parser. Proofread the email my colleague sent and correct its grammar.",
                   "python-expert", "editor")
        self.offer("Write an API reference for the booking service. Review the patch against the attached "
                   "requirements.", "technical-writer", "code-reviewer")
        self.offer("写一封邮件给文印部。请检查这段 Rust 代码的所有权约束。", "email-drafter", "rust-review")
        self.disable("python-expert")
        self.offer("Write a Python parser. Proofread the email from my colleague for grammar.",
                   "blocked", "editor")
        self.offer("Write a Python parser. Review the examples against the provided inputs.", "blocked")

    def test_external_material_and_newly_created_artifact_are_not_interchangeable(self):
        self.offer("Draft an email to the supplier. Proofread the email and keep the subject short.",
                   "email-drafter")
        self.offer("Draft an email to the supplier. Proofread the email I received yesterday for grammar.",
                   "email-drafter", "editor")
        self.disable("email-drafter")
        self.offer("Draft an email to the supplier. Proofread the email and keep the subject short.", "blocked")
        self.offer("Draft an email to the supplier. Proofread the email I received yesterday for grammar.",
                   "blocked", "editor")

    def test_a_new_object_can_share_a_framework_without_a_connector(self):
        pair = ("PixiJS v8 里有一组钟表指针要随表盘一起移动。用 Container 管理父子层级和局部坐标。"
                "把网页里的地址输入框嵌入 PixiJS 的搜索页，用 DOMContainer 跟随相机平移。")
        self.offer(pair, "pixijs-scene-container", "pixijs-scene-dom-container")
        self.disable("pixijs-scene-container")
        self.offer(pair, "blocked", "pixijs-scene-dom-container")

    def test_a_new_claim_is_not_evidence_for_a_preceding_report(self):
        self.disable("academic-researcher")
        self.offer("Write a literature review of these peer-reviewed papers on bamboo. "
                   "A newspaper says the moon is hollow. Check this claim against reliable sources.",
                   "blocked", "fact-checker")

    def test_a_verification_does_not_require_a_creation_verb(self):
        self.disable("rust-review")
        self.offer("检查仓库里的 Rust 代码有没有所有权问题。请对照原始资料核实结果，用一句话总结差异。", "blocked")
        self.disable("technical-writer")
        self.offer("Develop a developer guide for the scanning API. Keep your response short, "
                   "in the style of a letter.", "blocked")

    def test_evidence_may_precede_the_conclusion_without_becoming_a_substitute(self):
        cases = (
            "Find reliable sources. Use them to verify the claim that seals are fish.",
            "先调研多个来源，再用它们核实这个说法是否属实。",
            "Fact-check the claim that seals are fish. Research multiple sources for your verdict.",
            "核实这个说法是真是假。请调研多个来源支持结论。",
            "Gather credible sources and use those sources to fact-check the rumour about the new bridge.",
            "Find trustworthy primary sources. Then fact-check the claim about first aid.",
            "先查找多个可靠来源，然后核实这条传言是否属实。",
        )
        for text in cases:
            with self.subTest(text=text):
                self.offer(text, "fact-checker")
        self.disable("fact-checker")
        for text in cases:
            with self.subTest(text=text), patch("skill_engine.shortlist.describe",
                                               side_effect=AssertionError("unrelated source")):
                self.offer(text, "blocked")
                self.assertEqual(self.s.router().route(text, read=True)["decision"], "blocked")
        self.offer("Write an email to our accountant. " + cases[0], "email-drafter", "blocked")
        self.offer(cases[1] + "另外替我写封邮件给老师。", "blocked", "email-drafter")
        self.offer("Research multiple sources for an urban design report. Separately, "
                   "fact-check the claim about bird flight.", "deep-research", "blocked")

    def test_a_new_test_subject_is_a_real_deliverable(self):
        requests = (
            "Write an email to the supplier. Then use Vitest to test the purchase API.",
            "给供应商写一封邮件。再用 Vitest 验证订单函数的单元测试。",
        )
        for text in requests:
            with self.subTest(text=text):
                self.offer(text, "email-drafter", "vitest")
        self.disable("vitest")
        for text in requests:
            with self.subTest(text=text):
                self.offer(text, "email-drafter", "blocked")

    def test_class_in_code_is_not_a_physical_destination(self):
        self.offer("Where should I place the __init__ method in a Python class?", "python-expert")
        self.offer("Where do I go for the morning Python class?")
