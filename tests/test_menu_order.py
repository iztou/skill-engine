"""Only an uncommitted menu may use evidence about a product's workflow."""
from unittest import TestCase

from skill_engine import variants
from skill_engine.retrieval import routing_profile


def choice(product, *, host=False, requires=(), stale=False):
    return dict(provider="test", unavailable="source_changed" if stale else "",
                variant=dict(label=product, agents=["codex"] if host else [],
                             intents=[product], requires=list(requires)))


def decide(names, query, profile="next", capabilities=()):
    result = []
    entries = [choice(n) if isinstance(n, str) else n for n in names]
    with routing_profile(profile):
        decision = variants.choose(entries, "codex", query, list(capabilities), eligible=result)
    return decision["status"], [entries[i]["variant"]["label"] for i in result]


class MenuOrder(TestCase):
    products = ["qoder", "workbuddy", "zcode", "deepseek", "qwenwork"]

    def test_order_only(self):
        for words, expected in [
            ("插件包要进本地测试市场，说明安装更新流程", "zcode"),
            ("Help build an expert plugin with bilingual metadata", "qwenwork"),
            ("脚手架生成的插件在终端里怎么激活，主文件 PLUGIN.md 怎么写", "deepseek"),
            ("把连接器和 CLI 工具一起封装成一个插件包", "workbuddy"),
        ]:
            status, order = decide(self.products, words)
            self.assertEqual(status, "ambiguous")
            self.assertCountEqual(order, self.products)
            self.assertEqual(order[0], expected)
        self.assertEqual(decide(self.products, "Build a new plugin")[1], self.products)
        self.assertEqual(decide(self.products, "用本地市场安装插件", "stable")[1], self.products)

    def test_explicit_targets_are_never_replaced(self):
        self.assertEqual(decide(self.products, "给 Qoder 写插件并在本地市场安装")[1], ["qoder"])
        self.assertEqual(decide(self.products, "给 Qoder 或 WorkBuddy 打包双语插件")[1], ["qoder", "workbuddy"])
        self.assertEqual(decide(self.products[:-1] + [choice("qwenwork", stale=True)],
                                "Build a bilingual expert plugin")[1], [])
        requires = self.products[:-1] + [choice("qwenwork", requires=["node"])]
        self.assertNotIn("qwenwork", decide(requires, "Build a bilingual expert plugin")[1])
        self.assertEqual(decide(requires, "Build a bilingual QwenWork plugin"), ("unavailable", []))

    def test_product_family_and_host_tie_break(self):
        names = [choice("opendesign"), choice("clacky"), choice("claude", host=True)]
        self.assertEqual(decide(names, "做一个前端首页")[1][0], "claude")
        self.assertEqual(decide(names, "做一个支持 React 动效的活动页")[1][:2], ["clacky", "claude"])
        self.assertEqual(decide(["warp", "qwenwork", "soloent"], "给项目级技能安排目录")[1][0], "soloent")
        self.assertEqual(decide(["extra", "another", "unspecified"], "发布到本地市场")[1],
                         ["extra", "another", "unspecified"])

    def test_visual_direction_affects_only_the_authorized_menu(self):
        names = ["opendesign", "clacky", "claude"]
        for text in ("设计首屏的构图和用色方案", "Review the site's visual identity and color palette"):
            status, order = decide(names, text)
            self.assertEqual(status, "ambiguous")
            self.assertEqual(order, ["claude", "opendesign", "clacky"])
            self.assertEqual(decide(names, text, "stable")[1], names)
            self.assertEqual(decide(names, "Clacky " + text)[1], ["clacky"])
            self.assertEqual(decide(names[:2] + [choice("claude", stale=True)], text)[1], [])
