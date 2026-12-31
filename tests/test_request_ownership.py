"""Do not authorize an auxiliary action just because another target is unavailable."""
from unittest import TestCase
from unittest.mock import patch

from skill_engine import cooperation, intent, subtasks
from skill_engine.retrieval import norm, positive_request, routing_profile
from test_cooperation import host, library


class RequestOwnership(TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.s = host(self)
        names = ("requesting-code-review receiving-code-review code-reviewer verification-before-completion "
                 "vite plugin-creator digital-eguide python-expert rust-best-practices rust-port "
                 "gpui-kit gpui-kit-design-guides pixijs-events pixijs-accessibility fact-checker "
                 "modeldial opencode-go-key-setup academic-researcher technical-writer unocss "
                 "pixijs-create pixijs-core-concepts pixijs-migration-v8 pixijs-performance "
                 "pixijs-blend-modes pixijs-scene-sprite pixijs-scene-dom-container "
                 "manage-skills skill-discovery create-skill writing-skills frontend-design "
                 "hatch-pet visualization-expert html-ppt-taste-editorial mcp-builder "
                 "pinia vue vue-testing-best-practices pnpm understand-diff data-analyst debugger "
                 "understand understand-domain "
                 "writing-plans executing-plans subagent-driven-development understand-chat "
                 "web-design-guidelines deploy-to-vercel vercel-cli-with-tokens")
        library(self.s.home, **{n: "# Instructions\n" + n for n in names.split()})
        self.router = self.s.router()

    def check(self, prompt, *names):
        for mask in range(1 << len(names)):
            deny = {name: "disabled" for i, name in enumerate(names) if mask & (1 << i)}
            with self.subTest(query=prompt, denied=sorted(deny)), patch.dict(self.router.state.rules, deny):
                groups, rest = cooperation._batch(self.router, prompt, None, (), True, "summary")
                actual = [(k, [x.skill.name for x in choices])
                          for _, (k, _, choices) in groups if k != "none"]
                self.assertEqual(actual, [("blocked", []) if n in deny else ("select", [n]) for n in names])
                self.assertEqual(rest, 0)

    def test_deliverable_or_means(self):
        self.check("请在合并前发起独立代码审查。准备好起止提交和审查人要核对的边界用例，"
                   "最后收集反馈。", "requesting-code-review")
        self.check("请在发版前发起一次独立代码评审。另请逐条核对昨天收到的评审建议是否合理，"
                   "决定是否采纳。", "requesting-code-review", "receiving-code-review")
        self.check("帮我在 Vite 项目里写个开发插件，文件变化时让虚拟模块失效。", "vite")
        self.check("Build a Vite plugin to rewrite module imports during a dev build.", "vite")
        self.check("帮我做一个本地插件，把交付前的验证步骤串起来。", "plugin-creator")
        self.check("写个 Python 函数把中文数字转换成阿拉伯数字。", "python-expert")
        self.assertIn("digital-eguide", self.router._targets(norm("给阿拉伯语双页电子指南排版。"))[1])

    def test_shared_framework_needs_two_operations(self):
        self.check("把 GPUI Kit 的快捷操作接到主窗口，再按它的设计规范评估列表的视觉层级。",
                   "gpui-kit", "gpui-kit-design-guides")
        self.check("在 PixiJS 画布中实现拖拽选区，并让读屏用户用键盘访问座位信息。",
                   "pixijs-events", "pixijs-accessibility")
        self.check("给 PixiJS 的可拖动列表做一次无障碍审查，只检查屏幕阅读器和键盘焦点。",
                   "pixijs-accessibility")

    def test_scopes_end_at_a_new_proposition(self):
        self.check("Write a literature review of peer-reviewed papers on island ecosystems. "
                   "The museum's sign also claims this was the last island to be settled. "
                   "Verify that against the surviving records.", "academic-researcher", "fact-checker")
        self.check("Compile a literature review of peer-reviewed studies on trade. "
                   "Verify the dates against the original articles.", "academic-researcher")
        self.check("给数据组写一个 Rust 库，负责解析温度记录。再写个 Python 脚本生成不同时间步长的输入。",
                   "rust-best-practices", "python-expert")
        self.assertFalse(subtasks._BOUNDARY.search(norm("不同时间段的总额")))
        self.assertIn("look up", subtasks._BOUNDARY.split("review the patch and look up the results")[1])

    def test_explicit_names_and_denials_win(self):
        self.assertEqual(self.router._targets("use $plugin-creator for a vite plugin")[1], {"plugin-creator"})
        self.assertNotIn("python-expert", self.router._targets(
            positive_request(norm("写一个 Rust 模块，不要写 Python 脚本。")))[1])

    def test_choice_of_test_input_does_not_turn_tasks_into_alternatives(self):
        action = ("Use Vue Test Utils to mount the address form against a fake server. "
                  "Open the suggestions, select one and assert the emitted event.")
        other = "Create a Qoder plugin to generate page numbers."
        self.check(other + " " + action, "plugin-creator", "vue-testing-best-practices")
        self.check(action + " " + other, "vue-testing-best-practices", "plugin-creator")
        self.assertEqual(len(subtasks.split(self.router, "Use Vue Test Utils or write a Python script, "
                                          "select one and assert the event.")), 1)

    def test_product_and_a_different_existing_issue(self):
        self.check("把内部连接器和命令行打包成 WorkBuddy 插件。录播软件导出时崩溃了。"
                   "我有崩溃栈，请调试并修复它。", "plugin-creator", "debugger")
        self.check("接手新仓库，抽出模块和入口，生成一份架构知识图谱。"
                   "从门诊系统代码梳理挂号和取消业务，提取状态并生成业务流程图。",
                   "understand", "understand-domain")

    def test_check_on_the_same_result_is_one_operation(self):
        self.check("Analyze store sales with SQL, then check the estimates with pandas. "
                   "Also, create a Qoder plugin to generate page numbers.", "data-analyst", "plugin-creator")

    def test_which_artifact_is_under_review(self):
        self.assertNotIn("receiving-code-review", self.router._targets(
            norm("写一些评审意见，讲讲按钮状态、字号和颜色反差。"))[1])
        self.assertNotIn("visualization-expert", self.router._targets(
            norm("Design the seat legend and purchase drawer to match the new site."))[1])
        self.check("给前端视觉设计写一轮评审意见。标注稿的标题颜色不对，还需要评估按钮状态。",
                   "frontend-design")
        self.check("请核实评审人针对提交里死锁问题的反馈，逐条决定要不要采纳。",
                   "receiving-code-review")
        self.check("为 WorkBuddy 开发插件。草图的插件清单把 .mcp.json 放在二级目录，请批注正确路径和字段。",
                   "plugin-creator")
        self.check("Codex 桌面宠物的朝向盲评提示质量不佳。请按方向检查规则说明怎样处理。", "hatch-pet")
        self.check("网页编辑风 HTML 幻灯片要做静态预览，图表里的强调色给哪一根柱？",
                   "html-ppt-taste-editorial")

    def test_framework_is_carried_only_for_related_work(self):
        self.check("给 PixiJS 8 建个空白工程，用官方脚手架的模板做成无交互命令。", "pixijs-create")
        self.check("请把 PixiJS 7 的地图组件整体升到第八版。", "pixijs-migration-v8")
        self.check("Build a PixiJS nine-slice panel that keeps its corners unscaled.", "pixijs-scene-sprite")
        self.check("Trace one frame through the PixiJS renderer and explain where the render pipes run.",
                   "pixijs-core-concepts")
        self.check("The PixiJS texture should use overlay on one layer and multiply on the other.",
                   "pixijs-blend-modes")
        self.check("Profile our PixiJS seating chart for GPU memory and draw calls before and after culling.",
                   "pixijs-performance")
        self.check("用 GPUI Kit 的设计规则评估桌面界面。表格行密度和按钮间距应该如何调整？",
                   "gpui-kit-design-guides")

    def test_creation_execution_and_material(self):
        self.check("Turn this date picker into a Vue 3 component using script setup. "
                   "Expose the selected dates with defineModel and emit a typed event on mount.", "vue")
        self.check("Test the Vue 3 component using script setup. Mount it and assert the typed event.",
                   "vue-testing-best-practices")
        self.check("Before publishing our skill, test it against actual requests and near misses. "
                   "Revise the instructions, then rerun the same tests to verify the improvements.",
                   "writing-skills")
        self.check("按已经批准的实施计划在当前会话把登录模块做完。每个子任务交给独立子代理。",
                   "subagent-driven-development")
        self.check("计划已经写入 plans/ui.md。请在新会话按清单分批实施，逐批报告结果。",
                   "executing-plans")
        self.check("根据 OpenAPI 定义生成一份开发者接口手册，覆盖分页示例。", "technical-writer")
        self.check("这些包用 pnpm 管理。给依赖做本地补丁，重装并检查锁文件。", "pnpm")
        self.check("Use SQL and pandas to compare sales across stores in the warehouse data.", "data-analyst")
        self.check("Create a Vue single-file component with two typed defineModel bindings.", "vue")
        self.check("Put this branch on Vercel as a preview and give us the temporary URL.", "deploy-to-vercel")
        self.check("Query the existing codebase knowledge graph. Which code paths touch billing? "
                   "Show the path through the graph.", "understand-chat")
