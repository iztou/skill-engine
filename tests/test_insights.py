"""Recommendations use only observed normal routes and never activate or unstage a skill."""

from contextlib import closing
from datetime import datetime, timedelta
import json
import sqlite3
import unittest
from unittest.mock import patch

import test_observations


class Insights(unittest.TestCase):
    setUp = test_observations.Observations.setUp
    source = test_observations.Observations.source
    event = test_observations.Observations.event
    post = test_observations.Observations.post

    def skills(self):
        with closing(sqlite3.connect(self.home / "skills-manager.db")) as db, db:
            for name in ("occasional", "long-tail", "native-unused", "variant-a", "variant-b", "excluded"):
                desc = (
                    "Skill for collecting and grouping purchase orders by their destination city"
                    if name.startswith("variant")
                    else name
                )
                path = self.home / "skills" / name
                path.mkdir()
                (path / "SKILL.md").write_text(
                    "---\nname: " + name + "\n---\n## Purpose\nprivate customer list"
                )
                db.execute("INSERT INTO skills VALUES (?,?,?,?,1,'ok')", (name, name, desc, str(path)))
        self.live.workspace.change(
            "generic", 0, changes={"native-unused": "resident", "excluded": "disabled"}
        )

    def sample(self, offset=0, **kwargs):
        when = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=offset)
        with patch("skill_engine.events.time.time", return_value=when.timestamp()):
            return self.event(**kwargs)

    def test_distinct_normal_days_only_with_coverage_report(self):
        self.skills()
        for n in range(13):
            self.sample(n)
        for _ in range(10):
            self.sample()
        self.sample(13, source="debug")
        self.sample(13, agent="pi")
        t = self.sample(13)
        self.post("mark_traffic", agent="generic", ids=[t], traffic="test")
        r = self.post("insights", agent="generic")
        self.assertEqual((r["active_days"], r["required_days"], r["ready"]), (13, 14, False))
        self.assertFalse(r["recommendations"])
        self.assertEqual(r["traffic"], {"unknown": 0, "test": 1, "debug": 1, "normal": 23})
        self.assertEqual(r["statistics"]["total"], 23)
        self.assertEqual(r["statistics"]["p50_ms"], 11)
        self.post("mark_traffic", agent="generic", ids=[t], traffic="normal")
        self.assertTrue(self.post("insights", agent="generic")["ready"])
        self.assertFalse(self.post("insights", agent="pi")["ready"])

    def test_four_groups_unknown_native_scope_feedback_and_immutability(self):
        self.skills()
        first = self.live.workspace.snapshot("generic")
        for i in range(14):
            k = self.sample(i)
            self.sample(i, skill="variant-a")
        self.sample(skill="variant-b")
        self.sample(skill="long-tail")
        self.sample(skill="occasional")
        self.sample(3, skill="occasional")
        self.sample(skill="excluded")
        self.post("feedback", agent="generic", id=k, label="correct")
        before = self.post("records")["total"]
        data = self.post("insights", agent="generic")
        self.assertTrue(data["ready"])
        self.assertEqual(data["feedback"]["correct"], 1)
        picked = {r["name"]: r for r in data["recommendations"]}
        self.assertEqual(picked["modeldial"]["category"], "core")
        self.assertEqual(picked["occasional"]["category"], "on_demand")
        self.assertEqual(picked["long-tail"]["category"], "low")
        self.assertEqual(picked["variant-b"]["category"], "overlap")
        self.assertIn("variant-a", picked["variant-b"]["peers"])
        self.assertNotIn("native-unused", picked)
        self.assertNotIn("excluded", picked)
        self.assertGreaterEqual(data["unobserved_resident"], 1)
        self.assertEqual(self.live.workspace.snapshot("generic"), first)
        self.assertEqual(self.post("records")["total"], before)
        self.assertNotIn("private", json.dumps(data))

    def test_critical_feedback_never_promotes_the_rejected_selection(self):
        self.skills()
        for n in range(14):
            self.sample(n)
        self.sample(skill="occasional")
        for choice, actual, expected in [
            ("wrong", "long-tail", "occasional"),
            ("wrong", "variant-a", ""),
            ("should_skip", "variant-b", ""),
        ]:
            event = self.sample(skill=actual)
            self.post("feedback", agent="generic", id=event, label=choice, critical=True, expected=expected)
        rows = self.post("insights", agent="generic")["recommendations"]
        advice = {x["name"]: x for x in rows}
        self.assertEqual(advice["occasional"]["basis"], "critical")
        self.assertEqual(advice["occasional"]["missed"], 1)
        for name in ("long-tail", "variant-a", "variant-b"):
            self.assertEqual(advice[name]["critical"], 0)
            self.assertNotEqual(advice[name]["category"], "core")

    def test_simulation_matches_the_alternative_decision_without_real_rule_or_event(self):
        self.skills()
        params = dict(agent="generic", query="occasional", name="occasional", mode="resident")
        before = self.live.workspace.snapshot("generic")
        logs = self.post("audit")["total"]
        res = self.post("simulate", **params)
        self.assertEqual(res["current"]["decision"], "select")
        self.assertEqual(res["alternate"]["decision"], "resident")
        self.assertGreater(res["current"]["initial_bytes"], 0)
        self.assertEqual(res["alternate"]["initial_bytes"], 0)
        self.assertIsNone(res["native_bytes"])
        self.assertNotIn("private", json.dumps(res))
        self.assertEqual(self.post("records")["total"], 0)
        self.assertEqual(self.post("audit")["total"], logs)
        self.assertEqual(self.live.workspace.snapshot("generic"), before)
        self.post("simulate", 400, **dict(params, query="excluded", name="excluded", mode="on_demand"))
        self.post("simulate", 400, **dict(params, query="missing", name="missing"))
        self.post("simulate", 400, **dict(params, agent="codex", name="modeldial", mode="on_demand"))
        self.post("simulate", 400, **dict(params, mode="disabled"))
        self.post("simulate", 400, **dict(params, mode="resident", read=True))
        self.live.workspace.change("generic", 1, enabled=False)
        self.post("simulate", 400, **params)

    def test_explanation_visible_for_exact_match(self):
        r = self.post("debug", agent="generic", query="modeldial")
        self.assertEqual(r["explanation"]["stage"], "exact")
        self.assertEqual(self.post("stats", traffic="debug")["total"], 1)

    def test_confirmed_cost_criticality_and_demand_feedback_affect_advice(self):
        self.skills()
        for day in range(14):
            self.sample(day, agent="codex", skill="")
        i = self.sample(1, agent="codex", skill="occasional")
        self.post("feedback", agent="codex", id=i, label="correct", critical=True)
        self.assertTrue(self.post("record", id=i)["critical"])
        self.post("feedback", 400, agent="codex", id=i, label="correct", critical="true")
        self.post("feedback", agent="codex", id=i, label="correct")
        self.assertTrue(self.post("record", id=i)["critical"])
        missed = self.sample(agent="codex", skill="")
        self.post("feedback", agent="codex", id=missed, label="missed", expected="occasional")
        events = self.live.workspace.events
        for day in range(5):
            with patch(
                "skill_engine.events.time.time",
                return_value=(datetime.now() - timedelta(days=day)).timestamp(),
            ):
                meta = dict(
                    injected_bytes=5300,
                    baseline_bytes=5300,
                    legacy_bytes=5300,
                    part_count=0,
                    initial_parts=[],
                    trace="",
                )
                k = events.add(
                    "codex",
                    "desktop",
                    dict(decision="select", selected="long-tail", document=dict(bytes=5600)),
                    18,
                    "private",
                    usage=meta,
                )
                self.post("feedback", agent="codex", id=k, label="correct")
        r = self.post("insights", agent="codex")
        advice = {x["name"]: x for x in r["recommendations"]}
        self.assertEqual(advice["occasional"]["category"], "core")
        self.assertEqual(advice["occasional"]["critical"], 1)
        self.assertEqual(advice["occasional"]["reliability"], 50.0)
        self.assertEqual(advice["occasional"]["missed"], 1)
        self.assertIsNone(advice["occasional"]["confirmed_bytes"])
        self.assertEqual(advice["long-tail"]["confirmed_bytes"], 26500)
        self.assertEqual(advice["long-tail"]["basis"], "cost")
        self.assertEqual(advice["long-tail"]["category"], "core")
        self.assertEqual(advice["long-tail"]["reliability"], 100.0)
        self.assertEqual(self.post("insights", agent="pi")["recommendations"], [])

    def test_missing_receipt_requires_an_expected_confirmation_and_expiry(self):
        from skill_engine.usage import confirm

        e = self.live.workspace.events
        self.sample(agent="codex", source="desktop")
        for seconds in (0, 120):
            with patch("skill_engine.events.time.time", return_value=datetime.now().timestamp() - seconds):
                e.add(
                    "codex",
                    "desktop",
                    dict(decision="select", selected="modeldial", document=dict(bytes=400)),
                    11,
                    "private",
                    usage=dict(
                        injected_bytes=350,
                        baseline_bytes=350,
                        legacy_bytes=350,
                        part_count=0,
                        initial_parts=[],
                        trace="",
                        delivery=("a" if seconds else "b") * 32,
                    ),
                )
        r = self.post("insights", agent="codex")
        self.assertEqual(r["receipts"], dict(pending=1, missing=1, confirmed=0))
        self.assertEqual(r["statistics"]["usage"]["count"], 0)
        self.assertTrue(confirm(e.path, "a" * 32, 350))
        r = self.post("insights", agent="codex")
        self.assertEqual(r["receipts"], dict(pending=1, missing=0, confirmed=1))
        self.assertEqual(r["statistics"]["usage"]["count"], 1)
