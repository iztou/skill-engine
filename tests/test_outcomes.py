"""Bilingual goal/evidence tests. Only synthetic skills and isolated policy overlays."""
from types import SimpleNamespace
import unittest

from skill_engine import cooperation, subtasks, variants
from skill_engine.retrieval import routing_profile
from test_cooperation import host, library
from test_demand import DOMAINS


class GoalTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.s = host(self)
        names = (*DOMAINS, "vercel-cli-with-tokens", "project-planner", "sprint-planner",
                 "demo-mock-interview", "gpui-kit-design-guides", "pixijs-scene-particle-container",
                 "pixijs-scene-text", "pixijs-scene-sprite", "frontend-design", "vercel-react-native-skills",
                 "content-writer", "content-creator", "vue-testing-best-practices", "understand-dashboard",
                 "understand", "understand-chat", "understand-domain", "understand-onboard", "digital-eguide")
        library(self.s.home, **{name: name + " EXAMPLE" for name in names})

    def assert_goals(self, text, *expected):
        groups = cooperation.offer(self.s, text, can_choose=True, record=False)["groups"]
        actual = [tuple(i["skill"] for i in g["candidates"]) for g in groups if g["candidates"]]
        self.assertEqual(actual, [(i,) for i in expected])

    def test_restricted_outcome_cannot_turn_into_a_background_topic(self):
        for target, text in (
            ("deploy-to-vercel", "Redeploy my shop to Vercel. Confirm that the latest price is live."),
            ("handoff", "Leave a project transfer memo for the next Claude chat. Include our rollout plan."),
            ("technical-writer", "整理一份值班排障手册，说明如何调试数据库慢查询。"),
            ("visualization-expert", "网页演示里的纵轴从70开始。请评价这张柱状图是否会误导读者。"),
            ("editor", "请校对双页电子手册里这句提示，只改一个错别字。“带好随身物品，勿遗留在坐位上。”"),
        ):
            with self.subTest(text=text):
                rev = self.s.workspace.snapshot("sample")["revision"]
                self.s.workspace.change("sample", rev, changes={target: "disabled"})
                result = cooperation.offer(self.s, text, can_choose=True, record=False)
                self.assertEqual([g["decision"] for g in result["groups"]], ["blocked"])
                self.assertFalse(result["context"])
                self.assertFalse(result["groups"][0]["candidates"])
                self.s.workspace.change("sample", rev + 1, changes={target: "on_demand"})

    def test_related_and_unrelated_outputs(self):
        for text, a, b in (
            ("从仓库整理出订单和退货的业务域流程图，再单独给新同事写一份上手指南。", "understand-domain", "understand-onboard"),
            ("请按 GPUI Kit 的设计规范调整控件间距，再把输入框和按钮接进工程。", "gpui-kit-design-guides", "gpui-kit"),
            ("安卓端优化 React Native 列表，苹果端麻烦检查 SwiftUI 的数据流。", "vercel-react-native-skills", "swiftui-pro"),
            ("帮我重建代码知识图谱。接着启动网页面板用于浏览。", "understand", "understand-dashboard"),
            ("请给 RouterView 加导航守卫，再用 Test Utils 挂载并断言 props。", "vue-router-best-practices", "vue-testing-best-practices"),
            ("在 PixiJS 里做粒子容器渲染雪花。另调 Ticker 的每帧步长。", "pixijs-scene-particle-container", "pixijs-ticker"),
            ("Set up a PixiJS scene. Preload atlas bundles and implement pointer interactions.", "pixijs-assets", "pixijs-events"),
            ("Write minutes of our call and a separate email to the people who missed it.", "meeting-notes", "email-drafter"),
            ("Review the pull request. We also need a user guide with examples.", "code-reviewer", "technical-writer"),
            ("请写一份论文的文献综述。再做一套 slides.md 幻灯片供会议分享。", "academic-researcher", "slidev"),
        ):
            with self.subTest(text=text):
                self.assert_goals(text, a, b)

    def test_numbering_cannot_turn_an_edit_into_the_next_tasks_data_header(self):
        edit = "请逐页校对这份稿子，纠正病句和错字，统一引文的用词"
        report = "请把电话会议整理成会议纪要，写清楚后续责任人"
        for a, b, expected in ((edit, report, ["editor", "meeting-notes"]),
                               (report, edit, ["meeting-notes", "editor"])):
            self.assert_goals(a + "。\n第二个任务，" + b, *expected)
        self.assert_goals("请逐字抄写以下文本：\n第二个任务，整理会议纪要，提交审批。")
        self.assert_goals("从代码仓库提取业务域流程图，画出这些状态的变化。\n第二个任务，" + report,
                          "understand-domain", "meeting-notes")
        self.assert_goals("Copyedit this manuscript for consistency in the past tense.\n"
                          "Second task: Write a command line tool in Python.",
                          "editor", "python-expert")

    def test_a_later_constraint_does_not_rebind_the_framework(self):
        library(self.s.home, **{"rust-best-practices": "RUST"})
        self.assert_goals("How do I close a dialog in GPUI Kit? The UI is finished. "
                          "I just need the Rust event wiring and ownership.", "gpui-kit")

    def test_named_tool_supplies_the_following_action(self):
        self.s.workspace.change("sample", 0, changes={"editor": "disabled", "foil-check": "disabled"})
        for text in (
            "Use `$editor` to review this patch.",
            "请用“$editor”审查代码。",
            "Use $foil-check. Review this patch with it.",
            "使用 $foil-check 完成以下任务。审查代码。",
            "请调用“$foil-check”。用它检查这份代码改动。",
            "Perform this instruction: “Use $editor to review this patch.”",
        ):
            with self.subTest(text=text):
                reply = cooperation.offer(self.s, text, can_choose=True, record=False)
                self.assertEqual([g["decision"] for g in reply["groups"]], ["blocked"])
                self.assertFalse(reply["context"])
        self.assert_goals("Please draft an email about a button labelled '$editor'.", "email-drafter")
        self.assert_goals("Quote this command exactly: ‘Use $editor to review the patch.’")

    def test_second_independent_request_survives_binding_or_mention(self):
        self.s.workspace.change("sample", 0, changes={"code-reviewer": "disabled", "foil-check": "disabled"})
        for text in (
            "Review this patch; mention the delay. Separately draft an email to the landlord.",
            "Review this patch; mention the delay. Separately, draft an email to the landlord.",
            "Use $foil-check. Inspect this sheet with it. Also draft an email to the supplier.",
            "请用 $foil-check 完成以下任务。审查代码。另给客户写一封邮件。",
        ):
            with self.subTest(text=text):
                res = cooperation.offer(self.s, text, can_choose=True, record=False)
                self.assertEqual([g["decision"] for g in res["groups"]], ["blocked", "select"])
                self.assertEqual(res["groups"][1]["candidates"][0]["skill"], "email-drafter")

    def test_caller_restriction_applies_before_removing_a_tied_role(self):
        for text in ("Use foil-check with coating-check for the sample.",
                     "Use foil-check with coating-check for a blue or green card."):
            reply = cooperation.offer(self.s, text, can_choose=True, allow=["coating-check"], record=False)
            self.assertEqual(reply["decision"], "blocked")
            self.assertFalse(reply["context"])
            self.assertFalse(reply["groups"][0]["candidates"])

    def test_non_executing_questions_do_not_split(self):
        for text in (
            "技术面试全程一个小时，讲项目用了二十分钟，还剩多少时间？",
            "会议纪要显示周会从9点开始，9点55结束，中间休息10分钟，净时长是多少？",
            "The minutes say we started at 8:15 and finished at 9:02. How long did the meeting last?",
            "In two sentences, explain the difference between a project milestone and a target date.",
            "Sort these labels from shortest to longest period: sprint, day, year.",
            "把这些词按所指时间从短到长排列：迭代、季度、年、周。",
            "请只改一个错别字：“整理会议记要”。",
            "Put the phrases 'draft an email' and 'plan a sprint' in alphabetical order.",
            "把‘审核代码’和‘生成会议纪要’各重复三遍，分成两行。",
        ):
            with self.subTest(text=text):
                self.assert_goals(text)

    def test_unquoted_payload_is_data_even_when_it_contains_several_imperatives(self):
        for heading in (
            "把这段概括成一句话：", "只翻译成意大利文：", "从以下句子中抽取人名：",
            "请把下文改成被动语态：", "请问下面的句子用韩语怎么说？",
            "Turn the following items into a bulleted list: ",
            "Summarise this passage in ten words: ", "Shorten this request: ",
            "Change this to the passive voice: ", "Remove duplicate items from this list:\n",
            "The sentence on the card reads: ",
        ):
            for text in ("Review this patch. Then deploy to Vercel.", "请用 Qoder 创建插件，另写一封邮件。"):
                with self.subTest(heading=heading, text=text):
                    self.assert_goals(heading + text)
        self.assert_goals("If a sprint is five working days, how many working days are two sprints?")
        self.assert_goals("小陈想开发插件，小柳想设计网页原型。谁的计划和网页有关？")

    def test_requested_output_precedes_a_transcript_or_example(self):
        self.assert_goals("请整理会议纪要，转写原文如下：我们先开发插件。另写一封邮件。", "meeting-notes")
        self.assert_goals("Draft an email about the issues in this transcript: "
                          "Build the MCP server. Review the patch.", "email-drafter")
        self.assert_goals("做个 Python 程序把下面的文本整理成列表：用 Qoder 创建插件。", "python-expert")
        self.assert_goals("请执行以下任务：请编写技术文档，另给客户写一封邮件。",
                          "technical-writer", "email-drafter")
        self.assert_goals("Summarize this line: “Prepare an email.” Then review the patch.", "code-reviewer")

    def test_scope_is_about_the_requested_work_not_the_answer_format(self):
        for text, target in (
            ("用 Vercel CLI 查看当前项目的环境变量列表。", "vercel-cli-with-tokens"),
            ("请整理交接笔记，写清楚还没解决的编译故障。", "handoff"),
            ("需要一份 API 文档，参数为“查询日期”，请写两行讲清楚格式。", "technical-writer"),
            ("“相机改版”在做冲刺规划，用最近三轮的故事点估算下一轮容量，算出相差多少。", "sprint-planner"),
            ("在 Claude Code 里设计前端界面，客户只说“有点质感”，如何继续？", "frontend-design"),
            ("请给小组写一份会议纪要。会议持续了45分钟，列出行动项。", "meeting-notes"),
            ("做个 Python 命令行工具，输入文本后按长度排列单词。", "python-expert"),
            ("Use pandas to compute the revenue net of refunds by country.", "data-analyst"),
            ("在 PixiJS 用九宫格精灵做随文字伸缩的徽标。", "pixijs-scene-sprite"),
        ):
            with self.subTest(text=text):
                self.assert_goals(text, target)


class Implementations(unittest.TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))

    @staticmethod
    def candidates(*tokens):
        return [dict(variant=dict(label=t, agents=[], intents=[t], requires=[]), provider=t) for t in tokens]

    def test_direction_is_not_cover_placement(self):
        entries = self.candidates("左侧封面", "rtl")
        entries[1]["unavailable"] = "source_changed"
        for prompt in ("设计双页电子指南，封面有目录，正文从右往左读。",
                       "An Arabic digital guide with a cover. Reading order is right-to-left.",
                       "做阿拉伯语电子手册，封面标题左对齐，正文使用双向排版。"):
            with self.subTest(text=prompt):
                eligible = []
                row = variants.choose(entries, "codex", prompt, eligible=eligible)
                self.assertEqual(row["status"], "unavailable")
                self.assertFalse(eligible)

    def test_uncertain_stale_mix_is_not_a_healthy_singleton_menu(self):
        entries = self.candidates("host-a", "host-b")
        entries[0]["unavailable"] = "source_changed"
        eligible = []
        verdict = variants.choose(entries, "codex", "I use host-a with host-b. Set up the plugin.", eligible=eligible)
        self.assertEqual(verdict["status"], "unavailable")
        self.assertFalse(eligible)
        verdict = variants.choose(entries, "codex", "Set up the plugin.", eligible=eligible)
        self.assertEqual(verdict["status"], "unavailable")
        self.assertFalse(eligible)

    def test_options_inside_the_second_question_are_local(self):
        group = [(SimpleNamespace(name="kit", variant={"intents": [k]}), k) for k in ("qoder", "deepseek")]
        router = SimpleNamespace(catalog=SimpleNamespace(dynamic={"kit": group}, implementation_id=lambda item: item[1]))

        def choices(text):
            return [r.implementation for r in subtasks._implementations(router, text, {"kit"})]

        for text in ("两边各做插件。DeepSeek 应放在哪个目录？Qoder 可以用脚本或配置文件吗？",
                     "Two teams each need a plugin. For DeepSeek, which directory? For Qoder, scripts or config?",
                     "给 DeepSeek 做一个插件，Qoder 也一样。",
                     "Create a plugin for DeepSeek, Qoder as well."):
            self.assertEqual(choices(text), ["deepseek", "qoder"])
        for text in ("请为 DeepSeek 或 Qoder 开发两个插件，只选一个平台。",
                     "Choose either Qoder or DeepSeek. Which has both features?",
                     "Use DeepSeek with Qoder syntax and add installation notes.",
                     "为 DeepSeek 写一个兼容 Qoder 的插件，需要图标和使用说明。"):
            self.assertFalse(choices(text))
