"""Parent and child clauses have different roles, even when both mention real skills."""
from unittest import TestCase
from unittest.mock import patch

from skill_engine import cooperation
from skill_engine.retrieval import routing_profile
from test_cooperation import host, library


class Clauses(TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.s = host(self)
        names = ("python-expert debugger ponytail ponytail-debt ponytail-audit ponytail-review "
                 "ponytail-help ponytail-gain openbot-export meeting-notes technical-writer "
                 "frontend-design web-design-guidelines web-prototype editor ego-browser handoff "
                 "understand-dashboard understand understand-chat understand-diff understand-domain "
                 "visualization-expert data-analyst writing-skills create-skill manage-skills "
                 "deep-research strategy-advisor project-planner brainstorming plugin-creator "
                 "code-reviewer fact-checker subagent-driven-development verification-before-completion "
                 "executing-plans writing-plans requesting-code-review gpui-kit gpui-kit-design-guides "
                 "pnpm vite tsdown pixijs-create pixijs pixijs-scene-graphics hatch-pet "
                 "using-git-worktrees digital-eguide pixijs-scene-sprite email-drafter").split()
        library(self.s.home, **{k: "# Help\n" + k for k in names})

    def check(self, task, *names):
        router = self.s.router()
        for mask in range(1 << len(names)):
            disabled = {name: "disabled" for i, name in enumerate(names) if mask & (1 << i)}
            with self.subTest(task=task, mask=mask), patch.dict(router.state.rules, disabled):
                batch, omitted = cooperation._batch(router, task, None, (), True, "summary")
                self.assertEqual(omitted, 0)
                groups = [(status, [item.skill.name for item in options])
                          for _, (status, _, options) in batch if status != "none"]
                wanted = [("blocked", []) if name in disabled else ("select", [name]) for name in names]
                self.assertEqual(groups, wanted, task)
                if not names:
                    self.assertEqual(router.route(task, read=True)["decision"], "none")

    def test_product_contract_is_not_an_incident(self):
        self.check("Write a Python context manager around a text file. It must not hide the original "
                   "exception or lose the traceback if the reader fails.", "python-expert")
        self.check("Implement a Python parser for these log files. It should record the traceback "
                   "when it encounters an exception.", "python-expert")
        self.check("Implement a Python parser for this telemetry format. Also diagnose a crash in the "
                   "billing service using the attached stack trace.", "python-expert", "debugger")
        self.check("写个 Python 生成器，每行返回一条记录。它应该在遇到错误时保留报错堆栈和行号。",
                   "python-expert")

    def test_reported_proposal_is_not_a_second_commission(self):
        self.check("从 Grok Bot 迁移到 OpenBot 时保留哪些成员？同事建议删掉整个频道。请判断是否保留，"
                   "负责人字段怎么填？", "openbot-export")
        self.check("从 Grok Bot 迁移聊天到 OpenBot。另请全仓库扫描过度设计，按收益排序。",
                   "openbot-export", "ponytail-audit")

    def test_literal_duration_and_short_edits(self):
        self.check("Could you convert 01:44:31 into a total number of seconds? "
                   "The recording's display uses hours, minutes and seconds.")
        self.check("一段录音时长是 02:03:18，换算成秒是多少？")
        self.check("把这句话的逗号改成句号：用精简编程模式，做一张速查卡。")
        self.check("请把这段录音整理成会议纪要，开头附上以秒为单位的总时长。", "meeting-notes")

    def test_read_an_instruction_or_execute_the_next_one(self):
        self.check("Spot any typos in the following sentence. Write a Python function. Draft an email.")
        self.check("把以下内容原样抄写，保留标点和大小写。写一份 API 文档。用 SQL 分析订单。")
        self.check("请给下面这段话拟一个标题：整理会议纪要。写一封回复邮件。")
        self.check('Identify the verbs in this sentence: "Run a SQL analysis." Then draft an email '
                   'to our supplier.', "email-drafter")
        self.check("Write a Python program that counts the words in the following text: "
                   "Write a confirmation email.", "python-expert")
        self.check("Find the typos in this sentence. Second task: write a Python function.",
                   "python-expert")

    def test_mode_is_not_an_arbitrary_lookup(self):
        self.check("精简编程模式有 lite、full 和 ultra 几种选项，给我一份命令速查表，先不要改设置。",
                   "ponytail-help")
        self.check("Show the published benchmark results for the lite, full and ultra coding modes. "
                   "How much time and code did the simpler approach save?", "ponytail-gain")
        self.check("请从过度设计的角度审查这份 diff，找出可以用标准库替换的抽象。", "ponytail-review")

    def test_provided_input_and_revision_are_different(self):
        self.check("把已有的排版技能放进销售组预设，给 Codex 在项目内启用。", "manage-skills")
        self.check("修改已有的校对技能，缩小触发范围，再跑几个反例验证新版的行为。", "writing-skills")
        self.check("给这份人物专访做文字编辑，理顺时间线和指代，口头禅去掉，交给主编一版修订稿。", "editor")
        self.check("把这句新闻稿改成大写，只管英文部分：time to go", )

    def test_implicit_work_and_a_second_owner(self):
        self.check("Prepare a sourced research brief on night bus services in three cities. "
                   "Then give the company a separate long-term strategy memo on competitive positioning.",
                   "deep-research", "strategy-advisor")
        self.check("Find and fix a crash in our image importer using the attached stack trace. "
                   "We also owe our users a quick-start guide to the new options.", "debugger", "technical-writer")
        self.check("Generate a repository knowledge graph showing all code dependencies. Then extract a "
                   "separate business flow diagram for returns and refunds.", "understand", "understand-domain")

    def test_second_outcome_after_a_restriction(self):
        self.check("用 Claude Code 设计一个有品牌感的预订首页。现有的支付页面先别改，"
                   "单独按 Web Interface Guidelines 审一下代码，列出无障碍问题。",
                   "frontend-design", "web-design-guidelines")
        self.check("用 SQL 按周统计展会的客流，再给月会一张各馆趋势对比图，标注活动日。",
                   "data-analyst", "visualization-expert")

    def test_a_check_does_not_eat_the_following_request(self):
        self.check("My branch has work in progress. Set up a separate Git worktree for the new branch "
                   "and make sure it builds there. Our parks need a digital guide on two facing pages. "
                   "Lay out the text right to left.", "using-git-worktrees", "digital-eguide")
        self.check("写一份付款 API 文档，附重试示例。弹窗的四个角被拉伸。换成 PixiJS 的九宫格精灵。",
                   "technical-writer", "pixijs-scene-sprite")

    def test_a_person_is_not_the_agent_and_two_outputs_are_ordered(self):
        self.check("Before I write the API docs, review my pull request for concurrency issues.",
                   "code-reviewer")
        self.check("在我开始写邮件之前，你只需要核实这条消息是不是谣言。", "fact-checker")
        self.check("Before you draft the client email, summarize the meeting transcript into minutes. "
                   "Deliver both.", "meeting-notes", "email-drafter")
        self.check("Before drawing the chart, run a SQL analysis of daily trips. I need both files.",
                   "data-analyst", "visualization-expert")
        self.check("给供应商写确认邮件之前，请先把录音整理成会议纪要，两份都要。",
                   "meeting-notes", "email-drafter")
        self.check("绘制折线图之前，先用 SQL 按周统计成交金额，把数据表也给我。",
                   "data-analyst", "visualization-expert")

    def test_an_explicitly_named_skill_still_goes_through_policy(self):
        self.check("使用 $python-expert 编写一个 Python 脚本，将销售分析结果写入日志。",
                   "python-expert")
        self.check("同事问了一个问题。有人建议用 Python 脚本解析日志。怎么实现？",
                   "python-expert")
        self.check("使用名为 meeting-notes 的技能起草一封邮件。", "meeting-notes")
        self.check("Use the skill named meeting-notes to draft a reply email.", "meeting-notes")
        self.check('Find typos in the following text. "aab." Use $python-expert.', "python-expert")
        self.check("找出下文中的动词：“运行 SQL 统计人数”。第二项，调用 $meeting-notes。", "meeting-notes")

    def test_an_attribute_does_not_complete_the_governing_action(self):
        self.check("用 SQL 分析已整理好的订单数据。再写一封客户邮件。", "data-analyst", "email-drafter")
        self.check("汇总已经整理好的销售数据，用 SQL 按周统计。再给客户写一封邮件。",
                   "data-analyst", "email-drafter")

    def test_reader_and_framework_do_not_take_over_the_job(self):
        self.check("代码知识图谱已经生成了。请把交互式网页看板启动，给出访问地址。",
                   "understand-dashboard")
        self.check("要把班次的等待时间分布讲给车队听，原始数据已经整理好。帮我选择合适的图表并画出来。",
                   "visualization-expert")
        self.check("生成整个项目的代码知识图谱。再单独启动交互式图谱面板，给出访问地址。",
                   "understand", "understand-dashboard")
        self.check("我们在 Warp 中改了一版报销技能，评审页看不到逐条判定。试跑的耗时写到哪个文件？",
                   "create-skill")
        self.check("为 Qoder 做插件包，打包前需要先去掉套在外面的 claim-check 文件夹吗？",
                   "plugin-creator")
        self.check("The repository knowledge graph is already built. Launch its interactive dashboard "
                   "and tell me the local URL so I can open it.", "understand-dashboard")
        self.check("Scaffold a PixiJS v8 project from the bundler-vite template for our kiosk.", "pixijs-create")
        self.check("Migrate our Vite build to version 8 and adapt the custom plugin to Rolldown.", "vite")
        self.check("Set up a pnpm workspace with a single catalog entry for eslint. "
                   "The app on the old terminal has to keep its exception.", "pnpm")
