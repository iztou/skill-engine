"""Debug diagnostics only use the authorized route response, even with hidden contenders."""

from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from skill_engine.core import Router, Skill, State
from skill_engine.explanation import explain
from skill_engine.service import Service


class Guides:
    skills = (
        Skill("a", "ocean-tutor", "currents and tides private-description"),
        Skill("b", "leaf-guide", "green pigments"),
        Skill("c", "secret-drill", "private term"),
    )

    def read(self, *args):
        return {"content": "confidential-guide-body"}


class Explanations(unittest.TestCase):
    def show(self, query, *, similarities=None, hints=None, deny=None, limit=3):
        index = None
        if similarities is not None:
            index = Mock()
            index.similarities.return_value = dict(zip("abc", similarities, strict=True))
        service = Service(Path("/unused"), source="debug")
        service.hints = hints or {}
        service.index = index
        service.call = Mock(side_effect=AssertionError("must not reroute"))
        service.record_route = Mock(side_effect=AssertionError("must not log"))
        router = Router(
            Guides(),
            lambda s: State("disabled", "policy_disabled") if s.id == deny else State(),
            hints,
            semantic=index,
        )
        params = dict(query=query, limit=limit, read=True)
        result = router.route(**params)
        before = deepcopy(result)
        info = explain(service, params, result)
        self.assertEqual(result, before)
        self.assertEqual(info["decision"], result["decision"])
        self.assertEqual(info["reason"], result["reason"])
        self.assertEqual([m["name"] for m in result["matches"]], [m["name"] for m in info["candidates"]])
        serial = json.dumps(info, allow_nan=False)
        for private in ("confidential-guide-body", "private-description", "hiddenquestion"):
            self.assertNotIn(private, serial)
        if index:
            index.similarities.assert_called_once()
        return info

    def test_hybrid_shows_numeric_breakdown_in_ranking_units(self):
        info = self.show("hiddenquestion about tides", similarities=(0.6, 0.57, 0.1))
        self.assertEqual(info["stage"], "semantic")
        self.assertEqual(info["reason"], "close_semantic")
        self.assertEqual(info["thresholds"]["semantic_margin"], 4.5)
        self.assertEqual(info["margin"], 3.9)
        first = info["candidates"][0]
        self.assertEqual(first["score"], 60.9)
        self.assertEqual(first["similarity"], 0.6)
        self.assertEqual(first["lexical_bonus"], 0.9)
        self.assertIn("tides", first["terms"])
        self.assertIn("description", first["signals"])
        self.assertIn("semantic", info["signals"])

    def test_semantic_threshold_and_margin_are_inclusive(self):
        for best, second, reason in (
            (0.48, 0.435, "semantic"),
            (0.479999, 0.31, "weak_semantic"),
            (0.6, 0.5551, "close_semantic"),
        ):
            info = self.show("hiddenquestion", similarities=(best, second, 0.2))
            self.assertEqual(info["reason"], reason)
            self.assertEqual(info["thresholds"]["similarity"], 0.48)

    def test_visible_margin_does_not_disclose_hidden_runner_up(self):
        info = self.show("hiddenquestion", similarities=(0.74, 0.50, 0.72), deny="c")
        self.assertEqual(info["reason"], "close_semantic")
        self.assertEqual(info["margin_scope"], "visible")
        self.assertEqual(info["margin"], 24)
        self.assertNotIn("secret-drill", json.dumps(info))
        one = self.show("hiddenquestion", similarities=(0.74, 0.73, 0.50), limit=1)
        self.assertIsNone(one["margin"])

    def test_exact_hint_and_embedded_name_are_distinct(self):
        exact = self.show("$OCEAN-tutor")
        self.assertEqual(exact["stage"], "exact")
        self.assertEqual(exact["candidates"][0]["score"], 10000)
        self.assertIsNone(exact["candidates"][0]["lexical_bonus"])
        hint = self.show("hiddenquestion about breaking surf", hints={"ocean-tutor": ["Breaking surf"]})
        self.assertEqual(hint["stage"], "intent")
        self.assertIn("hint", hint["candidates"][0]["signals"])
        self.assertEqual(hint["thresholds"]["intent_margin"], 50)
        embedded = self.show("find ocean tutor for hiddenquestion")
        self.assertIn("named", embedded["candidates"][0]["signals"])
        weak = self.show("hiddenquestion about tides")
        self.assertEqual(weak["stage"], "lexical")
        self.assertIn("tides", weak["terms"])

    def test_removed_clause_and_filtered_queries_cannot_reappear(self):
        info = self.show("don't use leaf-guide, show ocean tutor for hiddenquestion")
        self.assertIn("negation_removed", info["signals"])
        self.assertNotIn("leaf", json.dumps(info))
        for query in ("don't use leaf-guide", "translate ocean tutor to english", "alphabetize ocean-tutor"):
            filtered = self.show(query)
            self.assertEqual(filtered["stage"], "filter")
            self.assertEqual(filtered["terms"], [])
            self.assertEqual(filtered["candidates"], [])

    def test_policy_and_implementation_reasons_remain_authoritative(self):
        blocked = self.show("secret-drill", deny="c")
        self.assertEqual(blocked["stage"], "policy")
        self.assertNotIn("secret-drill", json.dumps(blocked))
        result = dict(
            decision="blocked",
            reason="implementation_unavailable",
            implementation={"candidates": [{"label": "never-return-hidden-variant"}]},
            matches=[],
        )
        info = explain(Service(Path("/unused"), source="debug"), dict(query="hiddenquestion"), result)
        self.assertEqual(info["stage"], "implementation")
        self.assertNotIn("never-return", json.dumps(info))
