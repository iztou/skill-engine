"""A stale sibling must never change intent resolution."""

import unittest

import test_variants
from skill_engine.variants import choose


class IsolationTests(unittest.TestCase):
    post = test_variants.VariantTests.post
    setUp = test_variants.VariantTests.setUp
    fixture = test_variants.VariantTests.fixture
    register = test_variants.VariantTests.register
    grok = "把 Grok Bot 的助手导入到 OpenBot"
    hermes = "把 Hermes Agent 的助手导入到 OpenBot"

    def resolve(self, query):
        return self.live.call("route", dict(query=query, read=True), record=False)

    def test_isolate_changed_and_missing_implementation(self):
        self.register()
        original = self.resolve(self.hermes)
        stale = self.resolve(self.grok)
        for failure in ("changed", "missing", "symlink"):
            path = self.paths[0] / "SKILL.md"
            if failure == "changed":
                path.write_text(path.read_text() + " changed")
            elif failure == "missing":
                path.unlink()
            else:
                path.symlink_to(self.paths[1] / "SKILL.md")
            with self.subTest(failure=failure):
                after = self.resolve(self.hermes)
                self.assertEqual(after["decision"], "select")
                self.assertEqual(after["origin"], original["origin"])
                locked = self.resolve(self.grok)
                self.assertEqual(locked["decision"], "blocked")
                self.assertIn(
                    locked["reason"],
                    ("implementation_changed", "implementation_missing", "implementation_invalid"),
                )
                self.assertNotIn("document", locked)
                self.assertEqual(self.resolve("openbot-export")["decision"], "ambiguous")
                self.assertEqual(self.resolve("把 Grok 和 Hermes 导入到 OpenBot")["decision"], "ambiguous")
                with self.assertRaises(PermissionError):
                    self.live.call(
                        "load",
                        dict(
                            name="openbot-export",
                            query=self.grok,
                            implementation_id=stale["implementation"]["id"],
                        ),
                    )
        self.live.workspace.change("codex", 0, changes={"openbot-export": "disabled"})
        self.assertEqual(self.resolve(self.hermes)["decision"], "blocked")

    def test_no_substitution_when_all_changed(self):
        self.register()
        for path in self.paths:
            (path / "SKILL.md").unlink()
        for query in (self.grok, self.hermes):
            result = self.resolve(query)
            self.assertEqual(result["decision"], "blocked")
            self.assertEqual(result["reason"], "implementation_missing")

    def test_health_alone_is_not_an_intent(self):
        entries = [
            dict(variant=dict(intents=[s], requires=["node"], agents=["codex"], label=s), provider=s)
            for s in ("blue", "red")
        ]
        entries[0]["unavailable"] = "changed"
        vote = lambda q: choose(entries, "codex", q, ["node"])
        self.assertEqual(vote("make it")["status"], "ambiguous")
        self.assertEqual(vote("use red")["label"], "red")
        self.assertEqual(vote("use blue")["status"], "unavailable")
