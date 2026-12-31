"""Private local fixtures, no Codex process or model required."""
from unittest import TestCase

from skill_engine.hybrid import HybridSession, _shared, locate
from skill_engine.sections import split_guide
from test_cooperation import host, library
import test_variants


class SessionTests(TestCase):
    def setUp(self):
        self.s = host(self)
        self.session = HybridSession(self.s, "coating-check")
        self.menu = self.session.initial()
        self.ref = next(ref for g, ref in self.session.offers.items() if g.name == "coating-check")

    def test_preload_and_independent_query(self):
        self.assertNotIn("PRIVATE BODY", self.menu)
        self.assertIn("COATING PRIVATE BODY", self.session.read(self.ref))
        menu = self.session.dispatch("search_skills", {"query": "foil-check"})
        self.assertIn("foil-check", menu)
        ref = next(ref for g, ref in self.session.offers.items() if g.name == "foil-check")
        self.assertIn("FOIL PRIVATE BODY", self.session.dispatch("load_skill", {"reference": ref}))
        self.assertIn("Apply", self.session.read(self.ref, part="index"))
        self.assertIn("Read later.", self.session.read(self.ref, part="2"))
        self.assertNotIn("COATING PRIVATE BODY", self.session.read(self.ref, part="2"))

    def test_replay_and_extra_arguments(self):
        other = HybridSession(self.s, "coating-check")
        other.initial()
        with self.assertRaises(PermissionError):
            other.read(self.ref)
        for bad in ("0", "../", "index:0", "1000"):
            with self.assertRaises(ValueError):
                self.session.read(self.ref, part=bad)
        with self.assertRaises(ValueError):
            self.session.dispatch("load_skill", {"reference": self.ref, "path": "/tmp"})

    def test_changed_content(self):
        self.session.read(self.ref)
        library(self.s.home, **{"coating-check": "changed"})
        with self.assertRaises(PermissionError):
            self.session.read(self.ref)

    def test_policy_rechecked(self):
        self.s.workspace.change("sample", 0, changes={"coating-check": "disabled"})
        with self.assertRaises(PermissionError):
            self.session.read(self.ref)
        self.assertNotIn("coating-check", self.session.search("coating-check"))

    def test_paused(self):
        self.s.workspace.change("sample", 0, enabled=False)
        self.assertEqual(self.session.initial(), "")
        with self.assertRaises(PermissionError):
            self.session.read(self.ref)

    def test_exact_focus(self):
        pages = split_guide("# Start\nGeneric name\n# Actual\nvariable hue.mint\n# More\nGeneric name")
        self.assertEqual(locate(pages, 'Generic name "hue.mint"')[0], 1)

    def test_short_focus_uses_identifier_boundaries(self):
        pages = split_guide("# Intro\nassets and image\n# Files\nasset.tsx img2\n"
                            "# Code\nsrc/main.ts <img> .bundled_items")
        for term in [".ts", "img", "bundled"]:
            with self.subTest(term=term):
                self.assertEqual(locate(pages, term, focused=True), [2])

    def test_schemas_and_non_string_input(self):
        tools = self.session.definitions()
        self.assertEqual([tool["name"] for tool in tools], ["search_skills", "load_skill"])
        with self.assertRaises(ValueError):
            self.session.dispatch("load_skill", {"reference": self.ref, "part": 2})

    def test_block_intersection(self):
        a = "# Same\nShared paragraph.\n\nred\n# First\nconditional"
        b = "# Same\nShared paragraph.\n\nblue\n# Other\nconditional"
        self.assertEqual(_shared([a, b]), "# Same\n\nShared paragraph.")
        self.assertEqual(_shared([a, b, "# Same\ndifferent"]), "")


class VariantTests(TestCase):
    setUp = test_variants.VariantTests.setUp
    fixture = test_variants.VariantTests.fixture
    post = test_variants.VariantTests.post
    register = test_variants.VariantTests.register

    def test_exact_version_anchor_and_translation(self):
        from skill_engine.hybrid import _named_versions
        self.register()
        router = self.live.router()
        matches = _named_versions(router, "请按迁移 Hermes Agent 指南写函数 export_data()")
        self.assertEqual([m["name"] for m in matches], ["openbot-export"])
        self.assertEqual(_named_versions(router, "翻译成英文 迁移 Hermes Agent"), [])
        self.assertEqual(_named_versions(router, "Hermes Agent"), [])
        session = HybridSession(self.live, "请按迁移 Hermes Agent 指南写函数 export_data()")
        preview = session.initial()
        self.assertIn("迁移 Hermes Agent", preview)
        self.assertNotIn("迁移 Grok Bot", preview)

    def test_no_silent_substitution(self):
        self.register()
        session = HybridSession(self.live, "openbot-export")
        session.initial()
        refs = {g.label: ref for g, ref in session.offers.items() if g.name == "openbot-export"}
        self.assertEqual(len(refs), 3)
        self.assertNotIn("Export Grok", session.read(refs["各版本相同原文"]))
        self.assertIn("Export Grok", session.read(refs["迁移 Grok Bot"]))
        self.assertIn("Export Hermes", session.read(refs["迁移 Hermes Agent"]))
        (self.paths[0] / "SKILL.md").write_text("changed")
        with self.assertRaises(PermissionError):
            session.read(refs["迁移 Grok Bot"])

    def test_query_cannot_override_original_platform(self):
        self.register()
        session = HybridSession(self.live, "openbot-export 迁移 Hermes Agent")
        session.search("openbot-export 迁移 Grok Bot")
        self.assertEqual([g.label for g in session.offers if g.name == "openbot-export"],
                         ["迁移 Hermes Agent"])


class CompactPreviewTests(TestCase):
    def test_generic_contracts_and_library_requests(self):
        from skill_engine.hybrid import _preview
        hit = dict(name="manage-skills", score=90, mode="on_demand")
        for task in ("写函数 diff(old, new) 返回技能名", "Implement merge_tags(items) in Python",
                     "为项目 parser.py 编写单元测试"):
            self.assertEqual(_preview(task, [hit]), [])
        for task in ("按本机规范写函数 diff(old,new)", "使用 manage-skills 实现 diff()",
                     "按内部指南写函数 diff()"):
            self.assertEqual(_preview(task, [hit]), [hit])

    def test_compact_does_not_disable_manual_lookup(self):
        s = HybridSession(host(self), "写函数 compact(rows) 返回名称")
        self.assertEqual(s.initial(), "")
        self.assertIn("coating-check", s.search("coating-check"))

    def test_compact_budget_and_still_readable(self):
        from skill_engine.hybrid import _summary
        self.assertEqual(_summary("  short  text ", 38), "short text")
        self.assertEqual(len(_summary("文" * 200, 38)), 39)
        s = HybridSession(host(self), "coating-check")
        self.assertNotIn("search_skills", s.initial())
        ref = next(v for g, v in s.offers.items() if g.name == "coating-check")
        self.assertIn("PRIVATE BODY", s.read(ref, part="1"))
        self.assertNotIn("PRIVATE BODY", s.read(ref, part="1"))


class LegacyLoadingTests(TestCase):
    def test_other_hosts_keep_automatic_outline_and_multi_page(self):
        s = HybridSession(host(self), "coating-check")
        s.initial()
        ref = next(ref for g, ref in s.offers.items() if g.name == "coating-check")
        text = s.read(ref, focus="Read Apply")
        self.assertIn("COATING PRIVATE BODY", text)
        self.assertIn("Read later.", text)
        self.assertIn("2 More", text)
        for part in ("next", "multi"):
            with self.assertRaises(ValueError):
                s.read(ref, part=part)
