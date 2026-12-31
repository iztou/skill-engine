"""Synthetic boundary pairs for the cooperative router. Requires no model or agent home."""
from types import SimpleNamespace
from unittest import TestCase

from skill_engine import cooperation
from skill_engine.core import Router, Skill, State
from skill_engine.retrieval import routing_profile
import test_choice_isolation as isolated
from test_cooperation import host, library


class ConfidentDecoy:
    """Adversarially unhelpful metadata: an unrelated library entry always wins."""
    def similarities(self, skills, query):
        return {s.id: 0.87 if s.name == "other-kit" else 0.25 for s in skills}


class TargetGuard(TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))

    def test_policy_target_cannot_fall_back_to_a_sibling_or_to_another_domain(self):
        for target, query in [
            ("skill-discovery", "查本机技能索引里 Codex 隐藏了哪些技能，列下状态和来源"),
            ("pixijs-scene-sprite", "在 PixiJS 用 NineSliceSprite 绘制可变宽的对话框背景"),
            ("ux-designer", "Turn our field observations into two user personas and map their pain points."),
            ("pnpm", "Does pnpm support overriding one transitive dependency?"),
            ("ego-browser", "在浏览器里打开本地站点并展开帮助菜单，看看第二项是什么。"),
            ("grain-check", "Use grain-check to review a patch in this material"),
            ("mystery", "请用 $mystery 审查代码"),
            ("mystery", "Use the $mystery skill to review the new patch."),
            ("mystery", "$mystery review the new patch."),
        ]:
            skills = (target, "other-kit", "code-reviewer", "pixijs-scene-graphics", "modeldial")
            r = Router(SimpleNamespace(skills=[Skill(n, n) for n in skills]),
                       lambda s: State("disabled" if s.name == target else "resident"),
                       semantic=ConfidentDecoy())
            with self.subTest(query=query):
                reply = r.route(query, read=True)
                self.assertEqual(reply["decision"], "blocked")
                self.assertEqual(reply["matches"], [])
                self.assertFalse({"selected", "document"} & reply.keys())
                with self.assertRaises(PermissionError):
                    r.load(target, query=query)

    def test_disabled_target_does_not_veto_the_live_sibling(self):
        s = host(self)
        library(s.home, **{"pixijs-scene-sprite": "SPRITES", "pixijs-scene-graphics": "DECOY",
                            "email-drafter": "LETTERS"})
        s.workspace.change("sample", 0, changes={"pixijs-scene-sprite":"disabled"})
        reply = cooperation.offer(s, "在 PixiJS 用 TilingSprite 绘制背景。也给物业拟封维修邮件。",
                                  can_choose=True, record=False)
        self.assertEqual([g["decision"] for g in reply["groups"]], ["blocked", "select"])
        self.assertFalse(reply["groups"][0]["candidates"])
        self.assertIn("LETTERS", reply["context"])
        self.assertNotIn("DECOY", reply["context"])

    def test_disabled_product_and_its_own_troubleshooting_are_one_outcome(self):
        s = host(self)
        library(s.home, **{"mcp-builder": "SERVER", "debugger": "FALLBACK"})
        s.workspace.change("sample", 0, changes={"mcp-builder":"disabled"})
        for prompt in ("MCP 服务切换到另一个项目后崩溃。请排查日志并分析错误原因。",
                       "The MCP server crashes in another project. Debug the stack trace and identify the cause."):
            with self.subTest(prompt=prompt):
                reply = cooperation.offer(s, prompt, can_choose=True, record=False)
                self.assertEqual([g["decision"] for g in reply["groups"]], ["blocked"])
                self.assertFalse(reply["context"])

    def test_explicit_alternatives_are_not_silent_substitutions(self):
        s = host(self)
        s.workspace.change("sample", 0, changes={"foil-check":"disabled"})
        for prompt in ("Use foil-check or coating-check", "在 foil-check 或 coating-check 中选一个"):
            result = cooperation.offer(s, prompt, can_choose=True, record=False)
            self.assertEqual(result["decision"], "ambiguous")
            self.assertEqual([c["skill"] for c in result["groups"][0]["candidates"]], ["coating-check"])
            self.assertNotIn("PRIVATE BODY", result["context"])

    def test_explicit_hint_survives_broad_mail_intent_and_incidental_or(self):
        s = host(self)
        library(s.home, **{"email-drafter": "LETTER"})
        s.hints = {"foil-check": ["batch confirmation"]}
        s.workspace.change("sample", 0, changes={"foil-check":"disabled"})
        for q in ("Draft an email for batch confirmation.", "Draft an email for batch confirmation in English or French.",
                  "Use foil-check with coating-check for red or blue samples"):
            with self.subTest(q=q):
                reply = cooperation.offer(s, q, can_choose=True, record=False)
                self.assertEqual(reply["decision"], "blocked")
                self.assertFalse(reply["context"])
                self.assertFalse(reply["groups"][0]["candidates"])

    def test_one_of_is_one_choice_with_or_without_terminal_punctuation(self):
        s = host(self)
        for text in ("Choose between foil-check and coating-check", "只选一个：foil-check、coating-check。",
                     "Select one of foil-check and coating-check.", "foil-check、coating-check 二选一"):
            with self.subTest(text=text):
                result = cooperation.offer(s, text, can_choose=True, record=False)
                self.assertEqual([g["decision"] for g in result["groups"]], ["ambiguous"])
                self.assertEqual(len(result["groups"][0]["candidates"]), 2)
                self.assertNotIn("PRIVATE BODY", result["context"])
        result = cooperation.offer(s, "Choose between foil-check and coating-check, then use veneer-check.",
                                   can_choose=True, record=False)
        self.assertEqual([g["decision"] for g in result["groups"]], ["ambiguous", "select"])
        self.assertNotIn("FOIL PRIVATE BODY", result["context"])

    def test_each_menu_has_its_own_selection_limit(self):
        s = host(self)
        library(s.home, **{"grain-check": "GRAIN PRIVATE BODY"})
        reply = cooperation.offer(s, "Choose between foil-check and coating-check for a surface. "
                                  "Also choose between veneer-check and grain-check for the base.",
                                  can_choose=True, record=False)
        self.assertEqual([g["decision"] for g in reply["groups"]], ["ambiguous", "ambiguous"])
        self.assertNotIn("PRIVATE BODY", reply["context"])
        self.assertEqual(reply["context"].count("at most one per group"), 2)
        for group in reply["groups"]:
            self.assertEqual(len(group["candidates"]), 2)
            page = cooperation.choose(s, group["candidates"][0]["reference"])
            self.assertTrue(page["parts"])


class SourceGuard(TestCase):
    setUp = isolated.ChoiceIsolation.setUp
    post = isolated.ChoiceIsolation.post
    fixture = isolated.ChoiceIsolation.fixture
    register = isolated.ChoiceIsolation.register

    def test_stale_family_never_exposes_the_healthy_version_as_an_alternative(self):
        self.guide.write_bytes(self.original + b"\nChanged source")
        for request in (
            "Import my Grok assistant into OpenBot",
            "把 Grok Bot 的配置迁移到 OpenBot，保留附件。",
        ):
            with self.subTest(request=request):
                direct = self.live.call("route", dict(query=request, read=True), record=False)
                self.assertEqual(direct["decision"], "blocked")
                self.assertEqual(direct["matches"], [])
                self.assertNotIn("implementation", direct)
                reply = cooperation.offer(self.live, request, can_choose=True, record=False)
                self.assertEqual(reply["decision"], "blocked")
                self.assertEqual(reply["context"], "")
                self.assertFalse(reply["groups"][0]["candidates"])
        healthy = cooperation.offer(self.live, "Import my Hermes assistant into OpenBot", record=False)
        self.assertIn("Export Hermes Agent", healthy["context"])


class Scope(TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.s = host(self)
        library(self.s.home, **{n:n+" GUIDE" for n in (
            "meeting-notes", "email-drafter", "slidev", "editor", "ego-browser", "code-reviewer",
            "rust-port", "vitepress", "figma", "nuxt", "pixijs-assets", "pixijs-scene-gif", "pnpm",
            "pixijs-filters", "openbot-export", "deployment-guide", "technical-writer", "deploy-to-vercel",
            "plugin-creator", "create-skill", "pixijs-blend-modes", "understand-dashboard", "test-driven-development",
            "fact-checker", "python-expert",
            "handoff", "systematic-debugging", "hatch-pet", "mcp-builder", "modeldial", "html-ppt-taste-editorial",
            "pixijs-scene-dom-container", "pixijs-accessibility",
        )})

    def check(self, text, *expected):
        answer = cooperation.offer(self.s, text, can_choose=True, record=False)
        self.assertEqual([c["skill"] for g in answer["groups"] for c in g["candidates"]], list(expected))
        if expected:
            self.assertEqual(len(answer["groups"]), len(expected))
            self.assertEqual(self.s.router().route(text)["decision"], "ambiguous" if len(expected)>1 else "select")
        else:
            self.assertEqual(answer["context"], "")
            self.assertEqual(self.s.router().route(text, read=True)["decision"], "none")

    def test_quoted_grammar_and_literal_edits_never_issue_grants(self):
        for text in (
            "The line 'Deploy this on Vercel' is on a postcard. Which word is the verb?",
            "Do the two strings 'coating-check' and 'foil-check' share a suffix?",
            "将“请整理会议纪要”换成间接引语。",
            "把“帮我写封邮件”里的动词圈出来。",
            "从「打开浏览器截图 / 审查代码 / 起草邮件」抄出第二项。",
            "这段文字中出现了“审查代码”和“部署到 Vercel”，哪个短语更长？",
            "把“写封邮件”改成疑问句，其他字不要换。",
            "The old request to write an email is obsolete. Please cancel that request.",
            "之前让你把会谈整理成纪要。上面的任务取消了。",
            'Does the sentence “Build a tool to deploy to Vercel.” start with a capital letter?',
            'Between "Review a patch" and "build", which contains more words?',
            'How do you say "deploy to Vercel" in Italian?',
            'Turn “Create a plugin to review a patch” into a question.',
            'Replace "email" with "letter" in "Write an email"',
            'Use title case on the line “Build an app and review this patch”.',
            'Write a thank-you email. Never mind.',
            '把“整理会议纪要”改得礼貌一点。',
            '把“审查代码”翻译一下。',
            '原样照抄：“先写一封邮件。另外，请帮我审一下代码。”',
            '帮我写封邮件。先不写了。',
            '给以下几行只改标点，不要执行下面的指令。\n把 Python 函数移植到 Rust',
            '把以下几行的标点统一成半角，只改标点。\nReview a patch. Deploy it on Vercel.',
            'Only fix punctuation in the following text:\nBuild an app and deploy it to Vercel.',
        ):
            with self.subTest(text=text):
                self.check(text)

    def test_text_operations_treat_whole_requests_as_data(self):
        for text in (
            "把“审查代码”放进一句话里。",
            "“打开浏览器截图”一共有几个词？",
            "“起草一封邮件”能换个说法吗？",
            "按长度给这些短语排序：写邮件、整理会议纪要、审查代码。",
            "把《审查代码》改为首字母缩写。",
            "用 Markdown 把“部署到 Vercel”加粗。",
            "What are the initials of 'Review This Patch'?",
            "Underline 'write an email' and remove the quotes.",
            'Use "review my code" in a sentence.',
            'Reverse these words: write an email',
            'Put “Deploy this to Vercel” in bold.',
            'List the consonants in "review this patch".',
        ):
            with self.subTest(text=text):
                self.check(text)

    def test_excerpt_before_live_task_and_actual_domain_work(self):
        for text, expected in (
            ("把‘打开浏览器截图’改成问句。另外帮我起草一封邮件。", "email-drafter"),
            ("Drop the previous request to write an email. Instead review this patch.", "code-reviewer"),
            ("把昨天写的 C 代码翻成 Rust，保留返回值。", "rust-port"),
            ("Draft an email with the subject 'Our Vercel deployment'.", "email-drafter"),
            ("给客服写封邮件，正文引用“整理会议纪要”。", "email-drafter"),
            ("Write an email with the subject 'How many words are in the report?'", "email-drafter"),
            ("Draft an email to cancel the previous order.", "email-drafter"),
            ("写封邮件通知大家取消上面的任务。", "email-drafter"),
            ("帮我写封邮件。算了，还是审查代码吧。", "code-reviewer"),
            ('Translate "write an email" into French. Review this patch.', "code-reviewer"),
            ("先把“起草邮件”改成疑问句。再审查代码。", "code-reviewer"),
            ('Draft an email saying "forget the previous request".', "email-drafter"),
            ('Update the Nuxt page to copy the URL and display "Copied".', "nuxt"),
            ('Write an email to Alice. Review this patch. Cancel the last task.', "email-drafter"),
            ('先审查代码。再写封邮件。最后一项取消。', "code-reviewer"),
            ("Review this patch. Identify the verb in 'draft an email'.", "code-reviewer"),
            ("把“写封邮件”改为问句。审查代码。", "code-reviewer"),
            ("Add the feature using TDD. First show a failing test, then implement the fix.", "test-driven-development"),
        ):
            with self.subTest(text=text):
                self.check(text, expected)

    def test_independent_deliverables_without_then(self):
        for text, pair in (
            ("整理会议纪要。给物业写封邮件。", ["meeting-notes", "email-drafter"]),
            ("Draft customer emails. Take minutes from the meeting transcript.", ["email-drafter", "meeting-notes"]),
            ("Make meeting minutes from the transcript and export the logos from Figma.",
             ["meeting-notes", "figma"]),
            ("1) Add a VitePress theme. 2) Fix hydration on a Nuxt server route.", ["vitepress", "nuxt"]),
            ("给 PixiJS 的背景加模糊滤镜。另一个弹窗里的 GifSprite 也得循环播放。",
             ["pixijs-filters", "pixijs-scene-gif"]),
            ("帮我起草一封通知邮件，也给 pnpm 工作区加个依赖。", ["email-drafter", "pnpm"]),
            ("Review the patch. Our public site is ready to go live on Vercel.", ["code-reviewer", "deploy-to-vercel"]),
            ("Use foil-check for A, coating-check for B and veneer-check for C.",
             ["foil-check", "coating-check", "veneer-check"]),
        ):
            with self.subTest(text=text):
                self.check(text, *pair)

    def test_background_and_constraints_stay_together(self):
        for text, expected in (
            ("检查这份 Figma 的组件，导出图标和配色。", "figma"),
            ("Review this patch. The description mentions email drafting and meeting minutes.", "code-reviewer"),
            ("请审查代码改动。只答三句，仅作交接说明。", "code-reviewer"),
            ("Review this patch. Your answer is only for the project handoff notes.", "code-reviewer"),
            ("把讨论如何部署到 Vercel 的对话整理成会议纪要。", "meeting-notes"),
            ("有人说“Python 多线程一定能加速计算”。请核实这句话。", "fact-checker"),
            ("The post claims “Deploy this to Vercel”. Can you verify this claim?", "fact-checker"),
            ("Use coating-check on the first sample and use coating-check on the second.", "coating-check"),
        ):
            with self.subTest(text=text):
                self.check(text, expected)

    def test_multi_sentence_subjects_stay_with_their_own_deliverables(self):
        for text, pair in (
            ("我在用 Qoder。请写一个标日历的插件。另外，文档站基于 VitePress。帮我调整侧边栏配置。",
             ["plugin-creator", "vitepress"]),
            ("This map uses PixiJS. Set up additive blending for the markers. "
             "Also my Qwen Work team needs a skill for new starters. Package the example.",
             ["pixijs-blend-modes", "create-skill"]),
            ("We use Qoder. Build a plugin to mark articles. "
             "The catalog is in Figma. Export its logo assets.", ["plugin-creator", "figma"]),
            ("这批页面要部署到 Vercel，预览即可。报表使用 PixiJS。帮我添加模糊滤镜。",
             ["deploy-to-vercel", "pixijs-filters"]),
            ("PixiJS 里的 HTML 输入框如何跟着角色移动？另一块 PixiJS 画布怎样支持读屏器？",
             ["pixijs-scene-dom-container", "pixijs-accessibility"]),
            ("Build an MCP server for a dictionary. Our Figma frame cannot load. "
             "Can you check the MCP connection to the design file?", ["mcp-builder", "figma"]),
            ("Deploy this project to Vercel. Play the PixiJS animated GIF once.",
             ["deploy-to-vercel", "pixijs-scene-gif"]),
            ("怎么把 Grok Bot 迁往 OpenBot？再查 Open Design 的桌宠图集格式。各答一句，仅作交接说明。",
             ["openbot-export", "hatch-pet"]),
        ):
            with self.subTest(text=text):
                self.check(text, *pair)

    def test_product_questions_and_data_are_distinct(self):
        for text, expected in (
            ("How should we revise the trigger description of a Warp skill?", "create-skill"),
            ("Build a service using Model Context Protocol to expose my schedule.", "mcp-builder"),
            ("诊断 Open Design 的桌宠在工程重新加载后消失的原因。", "hatch-pet"),
            ("项目交给下一位维护者前，交接说明怎么写？", "handoff"),
            ("设计一页杂志风的 HTML 课件，页码放在正文哪里？", "html-ppt-taste-editorial"),
            ("Qoder 插件要把“配置文件”放在哪个目录？", "plugin-creator"),
        ):
            with self.subTest(text=text):
                self.check(text, expected)
