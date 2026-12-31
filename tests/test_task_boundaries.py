"""Distinguish independent requests from acceptance criteria in both negotiated entry points."""
import unittest

from skill_engine import cooperation, variants
from skill_engine.retrieval import norm, positive_request, routing_profile
from test_cooperation import host, library


class HostPreference(unittest.TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.items = [dict(provider=host, variant=dict(label=host, agents=[host], intents=[host], requires=[]))
                      for host in ("studio", "codex")]

    def choose(self, prompt="Package the artwork.", caps=()):
        eligible = []
        result = variants.choose(self.items, "codex", prompt, list(caps), eligible=eligible)
        return result["status"], eligible

    def test_host_ranks_the_menu_without_hiding_the_intended_product(self):
        self.assertEqual(self.choose(), ("ambiguous", [1, 0]))
        self.assertEqual(self.choose("Package the artwork for Studio."), ("selected", [0]))
        self.assertEqual(self.choose("Package the artwork for Codex."), ("selected", [1]))
        with routing_profile("stable"):
            self.assertEqual(self.choose(), ("selected", [1]))

    def test_unavailable_variant_is_never_replaced_on_implicit_or_explicit_mismatch(self):
        self.items[0]["unavailable"] = "source_changed"
        self.assertEqual(self.choose(), ("unavailable", []))
        self.assertEqual(self.choose("Package the artwork for Studio."), ("unavailable", []))
        self.assertEqual(self.choose("Package the artwork for Codex."), ("selected", [1]))
        self.items[0].pop("unavailable")
        self.items[1]["variant"]["requires"] = ["studio-renderer"]
        self.assertEqual(self.choose(), ("unavailable", []))
        self.assertEqual(self.choose("Package the artwork for Codex."), ("unavailable", []))
        self.assertEqual(self.choose(caps=["studio-renderer"]), ("ambiguous", [1, 0]))


class Boundaries(unittest.TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.host = host(self)
        skills = ("web-prototype", "plugin-creator", "create-skill", "test-driven-development",
                  "debugger", "editor", "email-drafter", "data-analyst", "python-expert", "meeting-notes",
                  "ux-designer", "content-writer", "using-git-worktrees", "academic-researcher",
                  "receiving-code-review", "code-reviewer", "rust-review", "swiftui-pro",
                  "pixijs-ticker", "pixijs-assets", "pixijs-accessibility", "mcp-builder",
                  "frontend-design", "pixijs-math", "pixijs-color", "pixijs-filters", "handoff",
                  "decision-helper", "technical-writer", "deploy-to-vercel", "rust-port")
        library(self.host.home, **{name: name + " example" for name in skills})

    def check(self, text, *names):
        response = cooperation.offer(self.host, text, can_choose=True, record=False)
        self.assertEqual([tuple(c["skill"] for c in g["candidates"])
                          for g in response["groups"] if g["candidates"]], [(n,) for n in names], text)
        if not names:
            self.assertFalse(response.get("context"))
        if len(names) == 1:
            self.assertEqual(len(response["groups"]), 1, text)
            self.assertEqual(self.host.router().route(text)["decision"], "select", text)

    def test_verification_of_created_item_uses_the_same_skill(self):
        text = ("Create a Warp skill for extracting dates. Run it against some transcripts, "
                "then refine the instructions if it misses any names.")
        self.assertNotIn("transcripts", positive_request(norm(text)))
        self.check(text, "create-skill")
        second = "Separately, draft an email to someone who missed the trip."
        self.check(text + " " + second, "create-skill", "email-drafter")
        workspace = self.host.workspace
        workspace.change("sample", workspace.snapshot("sample")["revision"], changes={"create-skill": "disabled"})
        blocked = cooperation.offer(self.host, text + " " + second, can_choose=True, record=False)
        self.assertEqual([g["decision"] for g in blocked["groups"]], ["blocked", "select"])
        self.assertEqual([c["skill"] for g in blocked["groups"] for c in g["candidates"]], ["email-drafter"])

    def test_genuinely_independent_software_test_stays(self):
        self.check("Write a Python script to read dates. Separately use test-driven development "
                   "to implement a new pricing rule starting with a failing test.",
                   "python-expert", "test-driven-development")

    def test_instruction_mentioned_for_wording_only(self):
        for query in (
            "我只要把命令转为大写：Create a plugin for ZCode.",
            "Turn the instruction to build a script that checks labels into a yes-or-no question.",
            "Convert the request to create an app that checks filenames into a yes-or-no question.",
            "Does the word deploy occur twice in this text: Deploy to Vercel and deploy again?",
            "找出下面标题的主语：开发一个 Python 脚本，检查错字。",
            "请把后面几行原封不动复制过来，不用执行。把网站部署到 Vercel。",
            "只解释代码评审和回复评审反馈的区别。",
        ):
            with self.subTest(query=query):
                self.check(query)

    def test_decision_in_one_clause_not_a_choice_between_two_requests(self):
        self.check("Draft an email asking about catering. We have three caterers. "
                   "Help us choose one with a weighted decision matrix.", "email-drafter", "decision-helper")
        self.check("Compare two training sites using weighted criteria and choose one. "
                   "Write a Python script to validate a file of prices.", "decision-helper", "python-expert")
        self.check("Use pandas to report repeat visitors by month. A different team needs this: "
                   "Port a C function to safe Rust and test it against the same data.", "data-analyst", "rust-port")

    def test_product_capabilities_are_not_instructions_to_process_text(self):
        self.check("在 ZCode 里开发插件，新功能给学生自动加标点，怎么交付新版本？", "plugin-creator")
        self.check("为画集制作一个单文件 HTML 原型，交付的文件名改为小写。", "web-prototype")
        self.check("从 main 建一个 Git worktree，给设计师调整页面排版用。", "using-git-worktrees")
        self.check("把这句话加上标点：“在 ZCode 里开发插件给画室用”")
        self.check("转为小写：Build a single page HTML prototype for a museum.")
        self.check("Translate the following: Create a Warp skill and test it on two calls.")

    def test_parallel_nouns_and_elliptical_verbs(self):
        self.check("Prepare a usability test script for our event search, plus a separate piece "
                   "of conversion copy for the registration page.", "ux-designer", "content-writer")
        self.check("Write a SQL query to count registrations by channel. Separately, make a Python utility "
                   "to move old photos into year folders.", "data-analyst", "python-expert")
        self.check("Pixi.js 8 的展板要把贴图分包，另给下拉菜单补上屏幕阅读器标签和键盘焦点。",
                   "pixijs-assets", "pixijs-accessibility")
        self.check("写一封展馆关闭的通知邮件，另请校对讲义，标出错别字。", "email-drafter", "editor")

    def test_an_object_or_output_constraint_does_not_open_another_guide(self):
        self.check("Build a plugin for ZCode to help stamp out parsing errors. Test it on the existing crash logs.",
                   "plugin-creator")
        self.check("为一本诗集制作独立的单文件 HTML 原型。给我一句交付约定。", "web-prototype")
        self.check("做一次 Rust 代码审查。看错误处理和栈上的内存开销，给出文件和行号。", "rust-review")
        self.check("给摄影活动做一个有品牌视觉的邀请函网页，按设计令牌实现。", "frontend-design")

    def test_brief_advice_versus_an_independent_handoff(self):
        self.assertNotIn("交接", positive_request("开发 zcode 插件。如何让用户试用?只给交接建议。"))
        self.assertIn("交接", positive_request("只给交接建议。"))
        self.check("开发 ZCode 插件。测试组没有终端命令，怎么更新插件？只给交接建议。", "plugin-creator")
        self.check("开发 ZCode 插件。另请为下一个会话写一份项目交接文档，列出进展与待办。",
                   "plugin-creator", "handoff")
        self.check("设计一个有品牌视觉的网站首页。主标题用哪种字体？给个更有画面感的开场。", "frontend-design")

    def test_specialization_of_unambiguous_requests(self):
        self.check("Synthesize the evidence from these peer-reviewed papers on feedback in language classes, "
                   "compare methods and cite the findings.", "academic-researcher")
        self.check("帮忙审查一下 SwiftUI 主页，重点看 Observation 和视图重绘开销，意见请带行号。", "swiftui-pro")
        self.check("Could you do a code review of our streaming parser and give line-level comments?", "code-reviewer")
        self.check("I received some code review comments. Help me evaluate the feedback.", "receiving-code-review")
        self.check("用 PixiJS 8 的 ColorMatrixFilter 给场景加褐色效果。", "pixijs-filters")
        self.check("让 Pixi.js 8 的角色按经过的毫秒数移动，保持不同刷新率下速度一致。", "pixijs-ticker")
