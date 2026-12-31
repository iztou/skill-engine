"""Counterfactuals: change the actor, object, requested operation or subject count."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from skill_engine import cooperation, subtasks
from skill_engine.retrieval import routing_profile
from skill_engine.task_model import NATIVE, Vote
from test_cooperation import host, library


class SubjectScope(TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.s = host(self)
        names = (
            "ego-browser web-prototype frontend-design plugin-creator create-skill "
            "technical-writer systematic-debugging receiving-code-review code-reviewer "
            "mcp-builder debugger fact-checker deep-research project-planner sprint-planner "
            "meeting-notes handoff rust-best-practices writing-plans executing-plans "
            "editor python-expert demo-mock-interview email-drafter decision-helper "
            "pixijs-create pixijs-performance pixijs-scene-mesh pixijs-ticker "
            "vue-testing-best-practices pnpm tsdown vitest web-design-guidelines "
            "visualization-expert understand-chat rust-review pixijs-math "
            "dispatching-parallel-agents subagent-driven-development hatch-pet"
        )
        library(self.s.home, **{k: "# Use\nBODY-" + k for k in names.split()})

    def disable(self, skill):
        ws = self.s.workspace
        ws.change("sample", ws.snapshot("sample")["revision"], changes={skill: "disabled"})

    def groups(self, text, *expected):
        reply = cooperation.offer(self.s, text, can_choose=True, record=False)
        actual = [tuple(c["skill"] for c in g["candidates"]) or (g["decision"],)
                  for g in reply["groups"] if g["decision"] != "none"]
        self.assertEqual(actual, [(k,) for k in expected], text)
        if not expected or expected == ("blocked",):
            self.assertEqual(reply["context"], "")
            self.assertEqual(self.s.router().route(text, read=True)["decision"], "blocked" if expected else "none")

    def test_user_interaction_in_a_prototype_is_not_a_browser_operation(self):
        examples = (
            "We're prototyping a globe in the browser where visitors can click a country. "
            "Make it a single HTML file, index.html. Try selecting a country to verify its flag appears.",
            "Build an interactive web prototype in one HTML file. "
            "Let the reader click a label in the browser to expand its definition.",
            "给地方博物馆做个单文件网页原型，孩子能在浏览器点汉字看笔顺。做好后点两次验证能不能重播。",
        )
        for query in examples:
            with self.subTest(query=query):
                self.groups(query, "web-prototype")
        self.disable("web-prototype")
        for query in examples:
            with self.subTest(query=query), patch("skill_engine.shortlist.describe",
                                                 side_effect=AssertionError("auxiliary read")):
                self.groups(query, "blocked")
        self.groups("Build an interactive web prototype in a single HTML file. "
                    "Separately, open the existing staging page in the browser and take a screenshot.",
                    "blocked", "ego-browser")

    def test_the_request_is_about_a_file_not_a_command_in_it(self):
        self.groups("我想看《古渡口》这张单文件网页原型。做好后用浏览器点几个图标确认状态。", "web-prototype")
        self.groups("登记站点要接入 MCP 服务。值班员要能直接读出结果“通过”，"
                    "另一个程序还要拿到批次号码和时间，返回格式怎么设计？", "mcp-builder")
        self.groups("物料入库的单文件网页原型宽度不对。给我一句评审意见，说明要保留的断点和交稿文件名。",
                    "web-prototype")

    def test_testing_the_main_artifact_does_not_unlock_another_role(self):
        self.groups("用 FastMCP 开发一个 MCP 服务。接着拿两组记录调试，确认能区分重名账号。", "mcp-builder")
        self.groups("给 Vue 组件写测试，用 Vue Test Utils 挂载，核对连续按键是否触发两次。", "vue-testing-best-practices")
        self.groups("用 tsdown 打包工具库并输出声明。打包完成后验证导入方能不能找到类型。", "tsdown")
        self.groups("Review this patch for code quality. Look for race conditions and cite the lines "
                    "that support each finding.", "code-reviewer")
        self.disable("code-reviewer")
        self.groups("Review this patch for code quality. Cite the lines that support each finding.", "blocked")

    def test_new_actors_have_separate_deliverables(self):
        self.groups("根据刚才团队回顾会的录音整理会议纪要。再根据故事点和团队假期排出下轮冲刺。",
                    "meeting-notes", "sprint-planner")
        self.groups("Write a small Rust crate to store park entrance IDs. The reception team needs "
                    "a WorkBuddy plugin for stock checks.", "rust-best-practices", "plugin-creator")
        self.groups("给文本搜索程序写一份用户排障教程，说明无结果时怎么查。"
                    "音响组还需要一个发给观众的通知邮件，帮忙起草。", "technical-writer", "email-drafter")

    def test_phase_of_planning_matters(self):
        self.groups("Read the approved feature spec and lay out an implementation plan. "
                    "Include how to test each stage.", "writing-plans")
        self.groups("Use the existing implementation plan and execute the steps in batches.", "executing-plans")

    def test_three_separate_requests_cannot_rebind_the_middle_subject(self):
        en = ("Prepare the meeting minutes for our conference call. Write a Rust crate for drawing "
              "street names. Review this JavaScript patch for code quality.")
        zh = ("把产品回顾会的录音整理成会议纪要。再依据讨论编写一份发给销售的提醒邮件。"
              "最后要对仓库里的 Rust crate 执行代码审查。")
        self.groups(en, "meeting-notes", "rust-best-practices", "code-reviewer")
        self.groups(zh, "meeting-notes", "email-drafter", "rust-review")
        self.disable("rust-best-practices")
        self.disable("email-drafter")
        self.groups(en, "meeting-notes", "blocked", "code-reviewer")
        self.groups(zh, "meeting-notes", "blocked", "rust-review")

    def test_permission_follows_the_object_even_when_evidence_is_shared(self):
        self.groups("Use our existing code knowledge graph to show how calls to the scanner are validated.",
                    "understand-chat")
        self.groups("用 Vue Test Utils 给卡片写组件测试，核对输入后触发的事件。"
                    "另外，核实一个说法是否属实，城里的大桥在去年五月关闭过。",
                    "vue-testing-best-practices", "fact-checker")
        self.groups("Use our existing code knowledge graph to answer a question about registration. "
                    "Separately, choose a chart to compare monthly sales trends.",
                    "understand-chat", "visualization-expert")
        self.groups("根据工期和团队故事点做一次冲刺规划。"
                    "另外，给我写一篇命令行工具的安装教程。", "sprint-planner", "technical-writer")

    def test_both_implementations_can_support_a_later_choice(self):
        group = [(SimpleNamespace(name="kit", variant={"intents": [name]}), name)
                 for name in ("deepseek", "qoder")]
        router = SimpleNamespace(catalog=SimpleNamespace(dynamic={"kit": group},
                                                        implementation_id=lambda item: item[1]))

        def versions(text):
            return [t.implementation for t in subtasks._implementations(router, text, {"kit"})]

        self.assertEqual(versions("We have DeepSeek here. A client has Qoder. Build both plugins "
                                  "so they can use either one."), ["deepseek", "qoder"])
        self.assertEqual(versions("Build both DeepSeek and Qoder plugins so the team can pick one "
                                  "for each project."), ["deepseek", "qoder"])
        self.assertEqual(versions("有两件任务，给档案组用 Qoder 做一个插件，给调度组用 DeepSeek 写一个插件。"),
                         ["qoder", "deepseek"])
        self.assertFalse(versions("Consider both DeepSeek and Qoder. Pick one so the team can start."))
        self.assertFalse(versions("For our two teams, deploy to Qoder or DeepSeek so that both can use it."))

    def test_operating_an_existing_file_and_prototyping_are_opposite_roles(self):
        for text in (
            "Open the existing single HTML file in the browser, click the Login button and take a screenshot.",
            "Please use browser automation to click the link in our existing single HTML file.",
            "打开浏览器访问现有的单文件网页原型，点开菜单截图。",
        ):
            with self.subTest(text=text):
                self.groups(text, "ego-browser")
        self.disable("ego-browser")
        self.groups("Open the existing single HTML file in the browser, click the Login button "
                    "and take a screenshot.", "blocked")

    def test_completion_is_not_always_a_check_of_the_same_object(self):
        self.disable("code-reviewer")
        self.disable("fact-checker")
        for end in ("写完后审查同事的代码有没有并发问题。", "写完后请核实昨天那条传言是否属实。"):
            with self.subTest(end=end):
                self.groups("给我起草一封通知邮件。" + end, "email-drafter", "blocked")

    def test_optional_extra_prose_does_not_erase_the_job(self):
        self.disable("demo-mock-interview")
        self.groups("Start a mock interview for a backend engineer. Tell me a joke before the first question.",
                    "blocked")
        self.groups("模拟一场后端工程师的模拟面试。先讲一个笑话。", "blocked")

    def test_function_of_an_artifact_is_not_a_request_to_perform_it(self):
        for text, name in (
            ("I need a Python script that reads customer email and automatically prepares meeting "
             "minutes from transcripts.", "python-expert"),
            ("Create a FastMCP server to generate meeting minutes from recordings.", "mcp-builder"),
            ("请用 FastMCP 写一个服务，让它接受邮件主题并对每封邮件进行事实核查。", "mcp-builder"),
            ("Build a WorkBuddy plugin to generate meeting minutes from uploaded recordings.", "plugin-creator"),
            ("我只要一封邮件，里面列出三个行动项：审查项目代码、部署到 Vercel、导出会议纪要。", "email-drafter"),
        ):
            with self.subTest(text=text):
                self.groups(text, name)
        self.disable("python-expert")
        self.groups("Write a Python script to generate the meeting minutes for the team.", "blocked")
        self.groups("Write a Python script to count attendees. Separately, prepare the meeting minutes "
                    "from the transcript.", "blocked", "meeting-notes")

    def test_parallel_clauses_inside_a_longer_chain(self):
        self.groups("先把会议录音整理成纪要，再给家长起草一封邮件，最后做一个单文件网页原型作为项目入口。",
                    "meeting-notes", "email-drafter", "web-prototype")
        self.groups("Draft meeting minutes from the recording and write an email to residents about the permit "
                    "decision. Design a separate web prototype for the application form in index.html.",
                    "meeting-notes", "email-drafter", "web-prototype")

    def test_measurement_of_the_current_result_is_not_a_second_task(self):
        q = ("Change the PixiJS 8 simulation to use the ticker's deltaMS. Limit the demo to 25 fps "
             "for a run, then remove the cap and compare the distances travelled.")
        self.groups(q, "pixijs-ticker")
        self.disable("pixijs-ticker")
        self.groups(q, "blocked")
        self.groups(q + " Separately, profile the frame drops and optimize the PixiJS 8 map.",
                    "blocked", "pixijs-performance")

    def test_user_is_asking_about_a_scenario_not_a_task(self):
        for q in (
            "In our lab, everyone who takes meeting minutes owns a violet cup. Lily owns one. "
            "Can we conclude that Lily takes the meeting minutes?",
            "The printed project handoff is 23 pages long, double-sided. Will the back of the final sheet be blank?",
            "那份会议纪要有十五页，双面打印。最后一张纸背面还有字吗？",
            "What's the German equivalent of “the meeting minutes are complete”?",
            "模拟面试时把考官名字喊错了，好尴尬。陪我吐槽两句吧。",
            "At mock interview night we had a silly Wi-Fi name. Can you suggest another pun for the network?",
        ):
            with self.subTest(text=q):
                self.groups(q)

    def test_a_meeting_topic_does_not_escape_its_denied_minutes(self):
        self.disable("meeting-notes")
        self.groups("开发 Qoder 插件是周会的议题。录音里说“小何明天补示意图”。帮我整理成会议纪要。",
                    "blocked")
        self.groups("今天的插件需求评审有录音，帮我整理会议纪要。另给 Qoder 开发一个独立插件。",
                    "blocked", "plugin-creator")

    def test_platform_constraints_are_not_independent_goals(self):
        self.groups("需要给第二代 Codex 桌面宠物重画新一轮走路动画，走路有几个方向？", "hatch-pet")
        self.groups("DeepSeek 的插件脚手架里有 MCP 配置说明和一份模型指南，文件分别归哪个目录？",
                    "plugin-creator")

    def test_retains_real_actions_on_the_same_topic(self):
        self.groups("Prepare meeting minutes from the transcript. Keep them short for double-sided printing.",
                    "meeting-notes")
        self.groups("Start a mock interview for a backend developer. Ask one question at a time.",
                    "demo-mock-interview")
        self.groups("Write a Python script to compute whether the last side of a double-sided report is blank.",
                    "python-expert")
        self.disable("editor")
        self.groups("Please proofread the following sentence for a misplaced modifier. Give the corrected sentence. "
                    "“I saw a tiny bird with binoculars.”", "blocked")

    def test_a_strong_native_vote_can_only_abstain(self):
        target = "demo-mock-interview"
        event = "The mock interview ended last night. Which ribbon would match my shirt?"
        with patch("skill_engine.task_model.assess", return_value=Vote(NATIVE, .41, target, .20)):
            self.groups(event)
            self.groups("Start a mock interview for a test engineer. Can you ask in English?", target)
            self.groups("Use $demo-mock-interview for our next exercise.", target)
        for score, other in ((.23, .11), (.39, .35)):
            with patch("skill_engine.task_model.assess", return_value=Vote(NATIVE, score, target, other)):
                self.groups(event, target)
        self.disable(target)
        with patch("skill_engine.task_model.assess", return_value=Vote(NATIVE, .41, target, .20)):
            self.groups(event, "blocked")
