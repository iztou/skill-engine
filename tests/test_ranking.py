import unittest
from skill_engine import Router, Skill


class IntentBoundaries(unittest.TestCase):
    def setUp(self):
        class Fixture:
            skills = tuple(Skill(str(i), n) for i, n in enumerate([
                "modeldial", "fact-checker", "rust-best-practices", "rust-port", "rust-review",
                "code-reviewer", "swiftui-pro", "test-driven-development", "deploy-to-vercel",
                "using-git-worktrees"
            ]))
        self.router = Router(Fixture())

    def test_rust(self):
        self.assertEqual(self.router.route("将 Python 模块改写为 Rust，使用惯用写法")["selected"], "rust-port")
        self.assertEqual(self.router.route("审查 Rust 代码的所有权和借用")["selected"], "rust-review")
        self.assertEqual(self.router.route("重写为 Rust，然后评审 Rust 补丁")["decision"], "ambiguous")

    def test_document_count_does_not_request_worktrees(self):
        q = "归档检查清单列出的两份不计入工作区的文档分别叫什么？"
        self.assertEqual(self.router.route(q)["decision"], "none")
        for q in ("给同一仓库准备两份代码", "我要两份工作区", "帮我把工作区分成两份"):
            self.assertEqual(self.router.route(q)["selected"], "using-git-worktrees")

    def test_explicit_exclusions(self):
        self.assertEqual(self.router.route("不要核实消息，只查模型排名")["selected"], "modeldial")
        self.assertEqual(self.router.route("不要做代码评审")["decision"], "none")
        self.assertEqual(self.router.route("不想切分支，单独开个独立工作区")["selected"], "using-git-worktrees")

    def test_simple_tasks(self):
        for q in ("给下列代码评审标题按字母排序", "把模型排名翻译成英文", "任务去重后按原顺序输出"):
            self.assertEqual(self.router.route(q)["decision"], "none")

    def test_specific_targets(self):
        for q, want in [("review this SwiftUI component", "swiftui-pro"),
                        ("请先写一个失败的用例再完成代码实现", "test-driven-development"),
                        ("发布到 Vercel 预览环境", "deploy-to-vercel")]:
            self.assertEqual(self.router.route(q)["selected"], want)
