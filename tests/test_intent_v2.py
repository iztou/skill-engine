"""Public minimal pairs for the optional routing profile. No release-set fixtures."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from skill_engine.core import Router, Skill, State
from skill_engine.service import Service


def router(*names, disabled=()):
    return Router(SimpleNamespace(skills=[Skill("s:" + n, n) for n in names]),
                  lambda s: State("disabled" if s.name in disabled else "on_demand"))


class Focus(TestCase):
    def setUp(self):
        profile = patch.dict(os.environ, SKILL_ENGINE_PROFILE="next")
        profile.start()
        self.addCleanup(profile.stop)

    def test_code_target_and_ordinary_translation(self):
        r = router("rust-port", "rust-best-practices", "code-reviewer", "email-drafter")
        for q in ("Translate an old C# codec into Rust", "把 Lua 的协议层翻成 Rust，保留所有类型"):
            self.assertEqual(r.route(q).get("selected"), "rust-port")
        for q in ("Translate 'port it to Rust' to Italian", "翻成俄语：帮我审查代码", "只把 code review 用大写重抄一遍",
                  "How many letters in 'draft an email'?", "给「代码评审」加书名号", "No review, just repeat: code review"):
            with self.subTest(q=q):
                self.assertEqual(r.route(q)["decision"], "none")

    def test_deliverable_outranks_subject(self):
        r = router("meeting-notes", "email-drafter", "code-reviewer", "using-git-worktrees",
                   "requesting-code-review", "receiving-code-review", "project-planner", "writing-plans",
                   "executing-plans", "vue", "vue-testing-best-practices", "vitepress", "technical-writer")
        for q, want in [
            ("不要起草邮件。把讨论 Git worktree 的例会录音整理成纪要", "meeting-notes"),
            ("以项目规划为主题，给同事拟一封通知邮件", "email-drafter"),
            ("邮件只是背景，目前先审查这个 PR", "code-reviewer"),
            ("I disagree with the pull request review comments. Check whether the suggestions make sense.", "receiving-code-review"),
            ("照着之前的实施计划开始干，做完一项停下来", "executing-plans"),
            ("Add sidebar navigation to our VitePress docs", "vitepress"),
            ("为 Vue 组件写 mock 测试", "vue-testing-best-practices"),
        ]:
            with self.subTest(q=q):
                self.assertEqual(r.route(q).get("selected"), want)
        self.assertEqual(r.route("先做项目规划，再独立写一封客户邮件")["decision"], "ambiguous")

    def test_exclusions_and_conflict(self):
        r = router("rust-port", "modeldial", "using-git-worktrees", "code-reviewer",
                   "email-drafter", disabled={"modeldial"})
        self.assertEqual(r.route("不用切换当前分支，另开工作目录修 bug").get("selected"), "using-git-worktrees")
        self.assertEqual(r.route("先不做代码审查，改成写封催款邮件").get("selected"), "email-drafter")
        self.assertEqual(r.route("先不做代码审查")["decision"], "none")
        self.assertEqual(r.route("查看编程模型近期是否降级")["decision"], "blocked")

    def test_new_directory_skill_has_no_built_in_phrase_or_api(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "skill-engine.json").write_text('{"schema":1,"type":"directory","library":"skills","workspace":"workspace"}')
            for name, desc in (("thermal-kit", "Analyze cryostat thermocouple drift records"),
                               ("charts-kit", "Build waterfall charts")):
                base = home / "skills" / name
                base.mkdir(parents=True)
                (base / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {desc}\n---\nGuide\n")
            files = {p: p.stat().st_mtime_ns for p in home.rglob("*")}
            service = Service(home)
            def route(q):
                return service.call("route", {"query": q}, record=False)
            self.assertEqual(route("Analyze thermocouple drift in my cryostat").get("selected"), "thermal-kit")
            self.assertEqual(route("What does drift mean?")["decision"], "none")
            self.assertEqual(route("Use charts-kit to plot this").get("selected"), "charts-kit")
            self.assertEqual(files, {p: p.stat().st_mtime_ns for p in home.rglob("*")})

    def test_structured_control_is_not_a_fresh_task(self):
        from skill_engine.hooks import prompt_text
        payload = '<send_user_message_question_reply>\n[{"answer":"写邮件"}]\n</send_user_message_question_reply>'
        self.assertEqual(prompt_text(payload), "")
        self.assertEqual(prompt_text(payload + "\n帮我写日报"), "帮我写日报")
        self.assertEqual(prompt_text([{"type":"tool_result","content":"写邮件"},
                                      {"type":"text","text":"再查一下模型榜单"}]), "再查一下模型榜单")
        self.assertEqual(prompt_text("请解释 tool_result 的作用"), "请解释 tool_result 的作用")

    def test_specific_library_entry_points(self):
        r = router("slidev", "pixijs", "pixijs-create", "pixijs-math", "pixijs-events",
                   "pixijs-scene-dom-container", "vercel-composition-patterns", "vue-testing-best-practices",
                   "vercel-react-best-practices", "pixijs-environments", "pixijs-scene-container")
        for q, skill in [
            ("Give my Slidev slides speaker notes and two-column layouts", "slidev"),
            ("给 PixiJS 场景加一层可交互 HTML 输入框", "pixijs-scene-dom-container"),
            ("Can I run PixiJS in a Web Worker?", "pixijs-environments"),
            ("PixiJS 中把坐标映射到另一个坐标系，支持矩阵变换", "pixijs-math"),
            ("帮我用脚手架搭一个新的 PixiJS 工程", "pixijs-create"),
            ("React 组件布尔属性太多，想用组合模式来重构", "vercel-composition-patterns"),
        ]:
            with self.subTest(q=q):
                self.assertEqual(r.route(q).get("selected"), skill)
