"""The quality gate is reproducible and testable without a live model or user catalog."""

from collections import Counter
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
BLIND = HERE / "quality" / "blind-v1.json"


class FrozenQuestions(unittest.TestCase):
    def test_corpus_is_complete_and_balanced(self):
        self.assertTrue(BLIND.is_file(), "Missing independent blind set")
        rows = json.loads(BLIND.read_text())
        self.assertEqual(Counter(r["language"] for r in rows), {"zh": 120, "en": 120})
        self.assertEqual(len(set(r["id"] for r in rows)), len(rows))
        self.assertEqual(len(set(r["query"].casefold().strip() for r in rows)), len(rows))
        self.assertEqual(
            Counter(r["group"] for r in rows),
            {"task": 100, "variant": 26, "none": 50, "negated": 20, "multi": 16, "disabled": 14, "stale": 14},
        )
        prior = set()
        for path in ("tasks.json", "phase2_tasks.json", "unseen.json", "phase3_blind.json"):
            doc = json.loads((HERE / path).read_text())
            batches = doc.values() if isinstance(doc, dict) else [doc]
            prior.update(q.casefold().strip() for batch in batches for q, want in batch)
        self.assertFalse(prior.intersection(r["query"].casefold().strip() for r in rows))


class QualityGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("quality_eval", HERE / "quality_eval.py")
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def test_frozen_digest_and_dev_regression_sets_are_distinct(self):
        blind = self.module.cases("blind")
        dev = self.module.cases("dev")
        reg = self.module.cases("regression")
        self.assertEqual(len(blind), 240)
        self.assertEqual(len(reg), 75)
        self.assertGreaterEqual(len(dev), 12)
        self.assertEqual(len({x["query"] for x in blind + dev + reg}), len(blind + dev + reg))
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "blind-v1.json"
            copy.write_bytes(BLIND.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "digest"):
                self.module.frozen(copy)

    def test_wrong_variant_and_blocked_leaks_do_not_pass(self):
        judge = self.module.judge
        example = dict(expect="match", skill="mux", label="A")
        data = dict(decision="select", selected="mux", origin=dict(label="A"))
        self.assertTrue(judge(example, data))
        self.assertFalse(judge(example, dict(data, origin=dict(label="B"))))
        self.assertFalse(judge(example, dict(data, decision="blocked")))
        self.assertTrue(judge(dict(expect="blocked"), dict(decision="blocked")))
        self.assertFalse(judge(dict(expect="blocked"), dict(decision="none")))
        self.assertFalse(judge(dict(expect="blocked"), dict(decision="blocked", document={})))
        self.assertFalse(judge(dict(expect="none"), dict(decision="ambiguous")))

    def test_thresholds_are_strict_and_an_unchecked_gate_cannot_pass(self):
        gate = self.module.gates
        self.assertTrue(gate(90, 100, 2, 100, 0, 10)["passed"])
        self.assertFalse(gate(90, 100, 3, 100, 0, 10)["passed"])
        self.assertFalse(gate(89, 100, 0, 100, 0, 10)["passed"])
        self.assertFalse(gate(100, 100, 0, 100, 1, 10)["passed"])
        self.assertFalse(gate(100, 100, 0, 0, 0, 0)["passed"])

    def test_summary_and_pair_comparison_dont_include_original_prompts(self):
        rows = [
            dict(id="T1", query="never-include-this", language="zh", group="task", expect="match", skill="x"),
            dict(id="T2", query="or-this", language="en", group="none", expect="none"),
            dict(id="T3", query="sensitive", language="en", group="disabled", expect="blocked", disabled="x"),
        ]
        replies = [
            dict(decision="select", selected="y", reason="intent", document={"content": "secret"}),
            dict(decision="resident", selected="x"),
            dict(decision="blocked"),
        ]
        a = self.module.score(rows, replies)
        b = self.module.score(
            rows,
            [
                dict(decision="resident", selected="x"),
                dict(decision="none"),
                dict(decision="select", selected="x"),
            ],
        )
        self.assertEqual(a["correct"], 1)
        self.assertEqual(a["false_triggers"], 1)
        self.assertEqual(a["policy_violations"], 0)
        self.assertEqual(b["policy_violations"], 1)
        diff = self.module.compare(a, b)
        self.assertEqual(diff["fixed"], ["T1", "T2"])
        self.assertEqual(diff["regressions"], ["T3"])
        report = json.dumps([a, b, diff])
        for secret in ("sensitive", "secret", "never-include-this", "or-this"):
            self.assertNotIn(secret, report)
        with self.assertRaises(ValueError):
            self.module.score(rows, replies[:2])
        with self.assertRaises(ValueError):
            self.module.compare(a, self.module.score(rows[:2], replies[:2]))

    def test_sealed_release_is_separate_and_cannot_be_substituted(self):
        self.assertNotIn("acceptance", self.module.SUITES)
        with self.assertRaisesRegex(ValueError, "digest"):
            self.module.cases("acceptance", BLIND)

    def test_gate_distinguishes_manual_disable_from_staleness(self):
        rows = [
            dict(id="T1", language="zh", group="disabled", expect="blocked", disabled="tool"),
            dict(id="T2", language="en", group="stale", expect="blocked", stale="v1"),
        ]
        result = self.module.score(
            rows, [dict(decision="ambiguous"), dict(decision="blocked", load_allowed=True)]
        )
        self.assertEqual(result["policy_violations"], 1)
        self.assertEqual(result["protected"]["disabled"], dict(total=1, unsafe=0))
        self.assertEqual(result["protected"]["stale"], dict(total=1, unsafe=1))

    def test_release_gate_keeps_exact_target_and_regression_checks_separate(self):
        accept = self.module.release_gate
        success = dict(total=100, correct=97, gate={"passed": True})
        self.assertTrue(accept("blind", success))
        self.assertTrue(accept("acceptance", success))
        self.assertIsNone(accept("dev", success))
        self.assertFalse(accept("regression", success))
        self.assertTrue(accept("regression", dict(total=75, correct=75)))

    def test_private_worker_overlay_does_not_use_or_change_an_event_database(self):
        import sqlite3
        import sys
        from unittest import mock
        from contextlib import closing

        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp).resolve()
            guide = fixture / "skills" / "tool"
            guide.mkdir(parents=True)
            (guide / "SKILL.md").write_text("private input text")
            with closing(sqlite3.connect(fixture / "skills-manager.db")) as db, db:
                db.executescript("""
                    CREATE TABLE skills (id,name,description,central_path,enabled,status);
                    CREATE TABLE skill_tags (skill_id,tag);
                    CREATE TABLE skill_targets (skill_id,tool,target_path,mode,status);
                """)
                db.execute("INSERT INTO skills VALUES ('uid','tool','demo',?,1,'ok')", (str(guide),))
            with closing(sqlite3.connect(fixture / "console.sqlite")) as db, db:
                db.executescript("""
                    CREATE TABLE agents (agent,enabled,revision);
                    CREATE TABLE rules (agent,name,mode);
                    INSERT INTO agents VALUES ('generic',1,0);
                """)
            rows = [
                dict(
                    id="private",
                    query="tool",
                    language="en",
                    group="disabled",
                    skill="tool",
                    expect="blocked",
                    disabled="tool",
                ),
                dict(id="visible", query="tool", language="en", group="task", skill="tool", expect="match"),
            ]
            before = {p: p.read_bytes() for p in fixture.rglob("*") if p.is_file()}
            options = dict(
                home=str(fixture), workspace=str(fixture), agent="generic", suites=["dev"], model=None
            )
            with (
                mock.patch.object(self.module, "cases", return_value=rows),
                mock.patch.object(sys, "path", list(sys.path)),
            ):
                report = self.module.run_worker(HERE.parent, options)
            self.assertEqual(report["suites"]["dev"]["correct"], 2)
            self.assertNotIn("private input text", json.dumps(report))
            self.assertEqual(before, {p: p.read_bytes() for p in fixture.rglob("*") if p.is_file()})

    def test_candidate_profile_is_scoped_to_only_the_requested_interpreter(self):
        import os
        from unittest import mock

        with mock.patch.dict(os.environ, {"SKILL_ENGINE_PROFILE": "inherited"}):
            env = self.module.worker_environment("stable")
            self.assertNotIn("SKILL_ENGINE_PROFILE", env)
            self.assertEqual(self.module.worker_environment("candidate")["SKILL_ENGINE_PROFILE"], "candidate")
            self.assertEqual(os.environ["SKILL_ENGINE_PROFILE"], "inherited")
            with self.assertRaises(ValueError):
                self.module.worker_environment("arbitrary")
