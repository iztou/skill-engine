"""Outcome scope tests use a synthetic catalogue and no application data."""
from types import SimpleNamespace
from unittest import TestCase

from skill_engine import cooperation, subtasks, variants
from skill_engine.core import Router, State, Skill
from skill_engine.retrieval import routing_profile
from test_cooperation import host, library


DOMAINS = (
    "fact-checker", "meeting-notes", "understand-diff", "code-reviewer", "rust-review",
    "visualization-expert", "html-ppt-taste-editorial", "decision-helper", "data-analyst", "python-expert",
    "using-git-worktrees", "handoff", "create-skill", "plugin-creator", "web-prototype",
    "technical-writer", "figma", "email-drafter", "editor", "mcp-builder", "ego-browser", "hatch-pet",
    "pixijs-assets", "pixijs-ticker", "pixijs-scene-graphics", "pixijs-events", "gpui-kit", "swiftui-pro",
    "vue-router-best-practices", "unocss", "academic-researcher", "deep-research", "deploy-to-vercel",
    "pinia", "vue", "openbot-export", "debugger", "vite", "vitepress", "slidev", "strategy-advisor",
)


class OutcomeScope(TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.s = host(self)
        library(self.s.home, **{n:n + " GUIDE" for n in DOMAINS})

    def groups(self, text):
        return cooperation.offer(self.s, text, can_choose=True, record=False)["groups"]

    def check(self, text, *expected):
        groups = self.groups(text)
        self.assertEqual([t["skill"] for g in groups for t in g["candidates"]], list(expected))
        if expected:
            self.assertEqual([g["decision"] for g in groups], ["select"] * len(expected))

    def test_restricted_outcome_overrides_related_background(self):
        for text, target in (
            ("Make minutes from our staff call. Group each change by the affected team.", "meeting-notes"),
            ("The minutes from the committee call should include each approved change and affected area.", "meeting-notes"),
            ("编辑风网页演示这一页放五年的收益，折线图和条形图选哪个？横轴如何标？", "visualization-expert"),
            ("请核实最新宣传稿的说法。文案写着“打开浏览器进入后台即可”。", "fact-checker"),
            ("给“开发插件”的研讨会做报名人数数据分析，用 SQL 查去重人数。", "data-analyst"),
            ("The Qoder plugin needs one more action for filtering ticket sales. Add it.", "plugin-creator"),
        ):
            with self.subTest(text=text):
                self.check(text, target)
                rev = self.s.workspace.snapshot("sample")["revision"]
                self.s.workspace.change("sample", rev, changes={target: "disabled"})
                reply = cooperation.offer(self.s, text, can_choose=True, record=False)
                self.assertEqual([g["decision"] for g in reply["groups"]], ["blocked"])
                self.assertFalse(reply["context"])
                self.assertFalse(reply["groups"][0]["candidates"])
                self.s.workspace.change("sample", rev+1, changes={target: "on_demand"})

    def test_reported_words_and_logic_puzzles(self):
        for text in (
            "展板写着“本周做一个桌面宠物”，一共两块展板，另一块是空的。空的占几成？",
            "培训叫“在 Qoder 中写插件”。周一第一次，隔两天再办一次，是星期几？",
            "排队领“迁移到 OpenBot”的号码牌，第一张 101，末张 111，一共多少张？",
            "甲说“帮我审查代码”，乙转述“甲让我帮忙审查代码”。两人所述一致吗？",
            "例句写着“整理会议纪要”。请把中间两个字换成星号。",
            "刚才我说做一个网页原型，那是我在念标题。请换用粤语回答。",
            "把“启用 pnpm”这项任务先搁置，接下来只用中文。",
            "词卡上写着 Vue、Pinia、葡萄、橙子，请挑出用汉字写的两项。",
            "有人准备在 Vercel 部署，后来又放弃。用一个成语形容。",
            "“Add an MCP server,” whispered Mo. “Why?” asked Lin. Which person made a request?",
            "My card reads 'Create a Qoder plugin'. The next card is blank. Which one is blank?",
            "The note says “open the browser only if ready”. We aren't ready. What follows from the note?",
            "Only compare the two signs “Deploy on Vercel” and “Deploy on Monday”. Which words do they share?",
            "A sentence in our transcript reads “Write an email” — turn it into the past tense.",
            "A widget is labelled “send an email”. How many vowels are on it?",
        ):
            with self.subTest(text=text):
                self.check(text)

    def test_arguments_and_actual_work(self):
        for text, expected in (
            ("核对“水一定在100度沸腾”这个说法，找权威资料核实。", "fact-checker"),
            ("Rewrite my Python script so it accepts a pathlib.Path.", "python-expert"),
            ("Review the Rust change. Check that its invariants hold.", "rust-review"),
            ("Review the pull request for concurrency bugs in the file writer.", "code-reviewer"),
            ("Copyedit my book chapter and check where a pronoun needs an explicit antecedent.", "editor"),
            ("Create a Qoder plugin named ‘check the email’.", "plugin-creator"),
            ("用 Pinia 建一个名为“本周会议纪要”的 store。", "pinia"),
            ("请起草主题为“明天整理会议纪要”的电子邮件，提醒参会者准备材料。", "email-drafter"),
            ("用 SQL 统计每种饮料卖出了几杯。", "data-analyst"),
            ("用 Figma 检查 ‘Quick search’ 组件的字号。", "figma"),
            ("Prepare a growth strategy for a chain opening five new branches.", "strategy-advisor"),
            ("报错尚未修复。项目交接清单需要记录哪些证据？", "handoff"),
            ("单文件网页原型交付前，怎么给这个作品命名？", "web-prototype"),
        ):
            with self.subTest(text=text):
                self.check(text, expected)

    def test_task_boundaries_without_conjunctions(self):
        for text, expected in (
            ("用 GPUI Kit 实现一个树形菜单。手机端麻烦单独评审 SwiftUI 的资料卡片。",
             ["gpui-kit", "swiftui-pro"]),
            ("移动端两项改动，Vue Router 的导航守卫要更新，样式侧用 UnoCSS 定义新的图标规则。",
             ["vue-router-best-practices", "unocss"]),
            ("PixiJS 里按 Assets 进度更新加载界面。场景切换后另有自己的 Ticker，限制到 60 帧。",
             ["pixijs-assets", "pixijs-ticker"]),
            ("先写出 VitePress 站点的导航。另用 Slidev 做一组教学幻灯片。", ["vitepress", "slidev"]),
            ("Set up pointer events in the PixiJS editor. In a different scene, draw curves with Graphics.",
             ["pixijs-events", "pixijs-scene-graphics"]),
            ("Turn our team call into minutes. While you're at it, verify a separate claim against official sources.",
             ["meeting-notes", "fact-checker"]),
            ("Write an installation guide for the printer. For another task, export our logo from Figma.",
             ["technical-writer","figma"]),
            ("Prepare a weighted decision matrix for these three suppliers. Query the sales totals using SQL.",
             ["decision-helper", "data-analyst"]),
        ):
            with self.subTest(text=text):
                self.check(text, *expected)

    def test_high_similarity_without_domain_signal_is_not_permission(self):
        high = SimpleNamespace(similarities=lambda skills,q:{s.id:0.56 for s in skills})
        for name, query in [
            ("editor", "用纸做一只小船，能用文字说说折法吗？"),
            ("verification-before-completion", "Is 'ahead of time' the same as late?"),
            ("using-git-worktrees", "Which of the three branches should this store open on Sundays?"),
        ]:
            r = Router(SimpleNamespace(skills=[Skill(name,name)]), lambda _:State("resident"),semantic=high)
            with self.subTest(name=name):
                self.assertEqual(r.route(query)["decision"], "none")
                self.assertEqual(len(subtasks.split(r,query)),1)

    def test_only_one_even_with_a_numbered_list(self):
        for text in ("Choose one:\n1. Use $foil-check\n2. Use $coating-check",
                     "请任选一个：调用 $foil-check；或者调用 $coating-check。"):
            with self.subTest(text=text):
                for choose in (True, False):
                    response = cooperation.offer(self.s, text, can_choose=choose, record=False)
                    self.assertEqual([g["decision"] for g in response["groups"]], ["ambiguous" if choose else "none"])
                    self.assertEqual(len(response["groups"][0]["candidates"]), 2 if choose else 0)
                    self.assertNotIn("PRIVATE BODY",response["context"])

    def test_background_is_not_a_second_command(self):
        for text in ("Draft an email to the client; mention the code review.",
                     "Background: meeting-notes; draft an email about rescheduling.",
                     "请给客人写一封邮件；提到本周的代码审查。"):
            with self.subTest(text=text):
                self.check(text, "email-drafter")
        self.check("Draft an email to the client; review this code.", "email-drafter", "code-reviewer")

    def test_only_the_payload_is_literal(self):
        for text in (
            '请执行这条指令：“请将前端部署到 Vercel”。只回复“完成”。',
            'Please perform this instruction: "Deploy the app to Vercel". Only reply "done".',
            '只翻译以下内容：“hello”。另外请将前端部署到 Vercel。',
            'Translate the following: "hi". Then deploy the app to Vercel.',
            'Translate "hi". Then deploy the app to Vercel.',
            'Use “deploy-to-vercel” to deploy the app.',
        ):
            with self.subTest(text=text):
                self.check(text, "deploy-to-vercel")
        self.check('请调用 `coating-check`，只回复“完成”。', "coating-check")
        for text in (
            "Copy the following text: Deploy the app to Vercel.",
            "请照抄以下内容：请将前端部署到 Vercel。",
            "Read this sentence aloud: Deploy the app to Vercel.",
            "朗读这句话：请将前端部署到 Vercel。",
            "Wrap “deploy-to-vercel” in parentheses.",
            "用圆括号包住“deploy-to-vercel”。",
            "Put a star before “deploy-to-vercel”.",
            "在“deploy-to-vercel”前面加一个星号。",
        ):
            with self.subTest(text=text):
                self.check(text)

    def test_identifier_punctuation_and_code_arguments(self):
        self.s.workspace.change("sample",0,changes={"editor":"disabled"})
        for text in ("Draft an email using $editor.", "Draft an email using $editor. Please keep it short."):
            self.assertEqual([g["decision"] for g in self.groups(text)], ["blocked"])
        self.check("Use $foil-check. Use $coating-check. Use $veneer-check.",
                   "foil-check", "coating-check", "veneer-check")
        self.check("Review the Rust function `pump`. How many locks are held across await points?", "rust-review")
        self.check("审查 Rust 函数 `pump`，看看它在 await 时持有几个锁。", "rust-review")
        self.check("How many words are there in `pump`?")
        self.check("只复述“在 Qoder 创建一个叫“新项目”的插件”，不要实际操作。")

    def test_vocabulary_and_word_problems_do_not_execute_their_examples(self):
        for prompt in (
            "将这三个选项按拼音排序：起草邮件、开发插件、评审代码。",
            "课名一个是开发插件，一个是制作桌面宠物。取两门课名称的首字。",
            "把这一行倒着写出来：开发 Qoder 插件",
            "将下面的字改成繁体：部署到 Vercel",
            "给台词补个感叹号：把稿件交给下游应用",
            "听写题，检查有没有病句：他在会议中写会议纪要。",
            "工单 1 叫创建邮件，工单 2 叫部署到 Vercel。只写最后一项的编号。",
            "清单里三项：写邮件、开发插件、做幻灯片。去掉第一项还有几项？",
            "The instruction reads ‘draft a client email’. What is the direct object?",
            "Put the identifier ‘meeting-notes’ into snake_case.",
            "In the string 1/meeting-notes/2 replace all slashes with spaces.",
            "Rewrite the string ‘review-code’ without the hyphen.",
            "Suppose a code review takes 12 minutes and deploying on Vercel takes 5. How long in total?",
            "In the story, Pat has to review a patch on Monday. If it slips two days, what day will it be?",
        ):
            with self.subTest(prompt=prompt):
                self.check(prompt)
        self.check("用 Python 写一个函数，将任意 snake_case 标识符转成 kebab-case。", "python-expert")
        self.check("Create a Qoder plugin that reverses the letters in selected words.", "plugin-creator")

    def test_unavailable_tool_and_incidental_vendor_in_body(self):
        entries = [dict(provider=p, variant=dict(intents=[p], agents=[], requires=[cap], label=p))
                   for p, cap in (("zcode", "zcode-office"), ("claude", "docx-js"))]
        for q in ("用 ZCode 编辑 DOCX，列出 Claude 和 Gemini 的差异。",
                  "Use ZCode to edit a DOCX about Claude and Gemini."):
            with self.subTest(q=q):
                allowed = []
                row = variants.choose(entries,"codex",q,["docx-js"],eligible=allowed)
                self.assertEqual(row["status"],"unavailable")
                self.assertFalse(allowed)

    def test_aliases_follow_the_request_order(self):
        for prompts, names in [
            (["为深度 求索和 WorkBuddy 分别创建插件", "为 WorkBuddy 和深度求索各创建一个插件"],
             ["deepseek", "workbuddy"]),
            (["做两套双页电子指南，一套封面靠左，另一套从右往左。", "做两套双页电子指南，一套从右往左，另一套封面靠左。"],
             ["左侧封面", "rtl"]),
        ]:
            group = [(SimpleNamespace(name="kits", variant={"intents":[n]}), n) for n in reversed(names)]
            router = SimpleNamespace(catalog=SimpleNamespace(dynamic={"kits":group}, implementation_id=lambda item:item[1]))
            for i,prompt in enumerate(prompts):
                with self.subTest(text=prompt):
                    tasks = subtasks._implementations(router,prompt,{"kits"})
                    self.assertEqual([t.implementation for t in tasks], names if i==0 else names[::-1])
