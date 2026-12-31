"""Offline checks for the pre-registered desktop tasks. Never open an Agent workspace."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
CASES = HERE / "desktop_v2_cases.json"
RULES = HERE.parent / "skill_engine" / "rules" / "implementations.v1.json"
DIGEST = "4b203b8d73fc5709e2555c058bf76bc76fb3508367a0133c8ccf6bfca87eaed9"
PILOT = {
    "create-skill", "digital-eguide", "frontend-design", "handoff", "hatch-pet",
    "html-ppt-taste-editorial", "mcp-builder", "openbot-export", "plugin-creator", "web-prototype",
}
DISABLED = {"using-git-worktrees", "modeldial", "fact-checker"}


class DesktopCases(unittest.TestCase):
    def test_frozen_tasks(self):
        self.assertTrue(CASES.is_file(), "Missing preregistered desktop tasks")
        self.assertEqual(sha256(CASES.read_bytes()).hexdigest(), DIGEST)

    def test_groups_and_targets(self):
        cases = json.loads(CASES.read_bytes())
        families = json.loads(RULES.read_bytes())["families"]
        self.assertEqual([r["id"] for r in cases], [f"D{i:02d}" for i in range(1, 25)])
        self.assertEqual(Counter(r["group"] for r in cases),
                         {"single": 6, "choice": 6, "multi": 6, "none": 3, "blocked": 3})
        self.assertEqual(len({r["query"].strip() for r in cases}), 24)
        self.assertEqual({r["disabled"] for r in cases if r["group"] == "blocked"}, DISABLED)
        choices, covered = set(), set()
        same_family = 0
        for row in cases:
            with self.subTest(case=row["id"]):
                group = row["group"]
                self.assertEqual("disabled" in row, group == "blocked")
                self.assertEqual("context" in row, group == "choice")
                targets = row["targets"]
                self.assertEqual(len(targets), {"single": 1, "choice": 1, "multi": 2}.get(group, 0))
                pairs = {(t["skill"], t["label"]) for t in targets}
                self.assertEqual(len(pairs), len(targets))
                if group == "multi" and len({name for name, _ in pairs}) == 1:
                    same_family += 1
                for name, label in pairs:
                    covered.add((name, label))
                    self.assertIn(name, PILOT)
                    rules = families[name]["rules"]
                    self.assertIn(label, {r["label"] for r in rules})
                    if group == "choice":
                        choices.add(name)
                        self.assertEqual(len(rules), 2)
                        context = row["context"].casefold()
                        self.assertTrue(context.strip())
                        for rule in rules:
                            self.assertNotIn("codex", rule["agents"].split())
                            cues = rule["phrases"].casefold().split("|")
                            query = row["query"].casefold()
                            self.assertFalse(any(cue in query for cue in cues),
                                             "The task reveals the implementation")
                            self.assertEqual(any(cue in context for cue in cues), rule["label"] == label)
        self.assertEqual(len(choices), 6)
        self.assertEqual({name for name, _ in covered}, PILOT)
        self.assertEqual(len(covered), 24)
        self.assertEqual(same_family, 2)

    def test_only_business_text_goes_to_the_agent(self):
        for row in json.loads(CASES.read_bytes()):
            with self.subTest(case=row["id"]):
                visible = row.get("context", "") + row["query"]
                self.assertTrue(row["query"].strip())
                self.assertTrue(row["verify"].strip())
                self.assertNotRegex(visible, r"(?i)(?:SKILL[.]md|[.]console|/Users/|engine section|"
                                           r"工具|指南原文|命令|按需加载|查阅|读取|调用|候选|第[一二三四五六七八九十0-9]+段)")
                for name in PILOT | DISABLED:
                    self.assertNotIn(name, visible.casefold())
                for target in row["targets"]:
                    self.assertNotIn(target["label"].casefold(), visible.casefold())


if __name__ == "__main__":
    unittest.main()
