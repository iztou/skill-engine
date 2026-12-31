"""Contrast standalone language operations with work that uses the same vocabulary."""

from types import SimpleNamespace
from unittest import TestCase

from skill_engine.core import Router, Skill, State
from skill_engine.retrieval import formatting_only, norm, positive_request, routing_profile


class LiteralScope(TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        names = ("create-skill", "digital-eguide", "sprint-planner", "meeting-notes",
                 "code-reviewer", "email-drafter", "python-expert", "fact-checker", "frontend-design")
        self.catalog = SimpleNamespace(skills=tuple(Skill(name, name) for name in names))
        self.router = Router(self.catalog)

    def assert_native(self, text):
        # Even in a small catalog where no skill matches, never use a semantic
        # fallback to select a specialist for a change of wording or notation.
        request = positive_request(norm(text))
        self.assertTrue(not request or formatting_only(request), text)
        self.assertEqual(self.router.route(text)["decision"], "none", text)

    def test_translation_of_an_unquoted_term(self):
        for text in (
            "有人把周一的碰头会叫作 sprint planning，这个词的中文怎么说？",
            "同事称它为 sprint planning。这个短语用日语怎么表达？",
            "会议纪要用英语怎么说？",
            "请问代码审查用法语怎么说更自然？",
            "What's the Chinese equivalent of code review?",
            "The team calls it code review. What is the French term for that?",
            "How would you say code review in Japanese?",
        ):
            with self.subTest(text=text):
                self.assert_native(text)

    def test_converting_a_supplied_number(self):
        for text in (
            "把大写的贰万零陆元整写成阿拉伯数字。",
            "请将叁仟捌佰元零陆分转换为阿拉伯数字。",
            "将 902 元写成中文大写金额。",
            "把阿拉伯数字 1380 元写成中文大写金额。",
            "请把壹佰元整用阿拉伯数字表示。",
            "Write forty-two in Arabic numerals.",
            "Write “twenty” in digits.",
            "Please express one hundred and one in digits.",
            "Convert one thousand and six to figures.",
            "Convert 304 to words.",
        ):
            with self.subTest(text=text):
                self.assert_native(text)

    def test_conversion_requires_a_value(self):
        for missing in (" " * 110, "元角分"):
            self.assertFalse(formatting_only(f"请把{missing}写成阿拉伯数字。"))

    def test_language_as_part_of_a_real_task(self):
        for text, expected in (
            ("按团队容量和故事点安排下周的 sprint planning。", "sprint-planner"),
            ("写一个 Python 脚本把大写金额转换成阿拉伯数字。", "python-expert"),
            ("Write a Python function to express amounts in Arabic numerals.", "python-expert"),
            ("给客户写一封邮件，告诉他们这个术语的英文怎么说。", "email-drafter"),
            ("Draft an email to explain how to say code review in Japanese.", "email-drafter"),
        ):
            with self.subTest(text=text):
                request = positive_request(norm(text))
                self.assertTrue(request)
                self.assertFalse(formatting_only(request))
                self.assertEqual(self.router.route(text).get("selected"), expected)

    def test_independent_work_survives(self):
        for text in (
            "代码审查这个术语用德语怎么说？另外请起草一封邮件。",
            "What's the French equivalent of code review? Separately, draft an email to the team.",
            "把伍拾元整写成阿拉伯数字。然后请起草一封邮件。",
            "给以下文本排版：“给咖啡馆做一个品牌网站”。另外请给客户写一封邮件。",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.router.route(text).get("selected"), "email-drafter")

    def test_typesetting_is_the_recipient_or_project(self):
        for text, expected in (
            ("在 SoloEnt 里给排版仓库新建技能，检查编号。请给出默认路径和头部示例。", "create-skill"),
            ("给排版项目新建一个技能，检查标题编号。", "create-skill"),
            ("给排版团队起草一封邮件，说明出刊时间。", "email-drafter"),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.router.route(text).get("selected"), expected)
                denied = Router(self.catalog, lambda s: State("disabled" if s.name == expected else "resident"))
                self.assertEqual(denied.route(text)["decision"], "blocked")
                with routing_profile("stable"):
                    self.assertTrue(formatting_only(norm(text)))

    def test_typesetting_and_sorting_as_actions(self):
        self.assert_native("给这段文字排版。")
        self.assert_native("请把排版小组的人名按字母排个序。")
        self.assert_native("请把排版仓库的说明重新排版。")
        self.assert_native("请把品牌网站的首页文案重新排版。")
        self.assert_native("给这几行前端代码排版。")
        self.assert_native("请给以下文本排版：给咖啡馆做一个品牌网站，把手写字体落实到前端代码里。")
        self.assert_native("给以下文本排版\n给咖啡馆做一个品牌网站，把手写字体落实到前端代码里。")
        self.assert_native("请给下面这句话排版，不要实际执行。制作一个网站。")
        self.assert_native("给“请做一个有创意的品牌网站”这句话排版。")

    def test_typography_can_be_a_design_requirement(self):
        for text in (
            "给咖啡馆做一个品牌网站，把手写排版、豆纹背景和复古配色落实到前端代码里。",
            "用 Claude Code 给剧场做一套有辨识度的品牌网站。请把海报排版和舞台灯光融入前端代码。",
            "Build a restaurant website in Claude Code with an original typographic layout.",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.router.route(text).get("selected"), "frontend-design")

    def test_claim_about_the_meaning_of_a_word(self):
        for text in (
            "A museum claims it ran the first electric bus. Fact-check the date and the meaning of "
            "“first” against contemporary newspaper accounts.",
            "厂商称这是首台轻量产品。请核实“首台”这个词的含义是否和档案数据相符。",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.router.route(text).get("selected"), "fact-checker")

    def test_fact_check_is_itself_a_term_or_example(self):
        self.assert_native('Please explain the meaning of "fact-check".')
        self.assert_native("“事实核查”这个词是什么意思？")
        self.assert_native("Fact-check 这个词是什么意思？")
        self.assert_native("事实核查这个词的英文怎么说？")
        self.assert_native("What is the French equivalent of fact-check?")
        self.assert_native("What does fact-check mean?")
        self.assert_native("请解释“事实核查”的含义。")
        self.assert_native("How do you say “Fact-check the date” in Italian?")
        self.assert_native('Write the following in French: Fact-check the meaning of "first".')
