"""Synthetic checks for the offline veto comparison. No model or catalog required."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_role_veto as veto


class RoleVetoTest(unittest.TestCase):
    def test_any_offer_outweighs_a_sibling_block(self):
        option = SimpleNamespace(skill=SimpleNamespace(name="alpha"), label="v1")
        batch = [("x", ("blocked", "", [])), ("y", ("ambiguous", "", [option]))]
        self.assertEqual(veto.outcome(batch), "delivery")
        self.assertEqual(veto.outcome(batch[:1]), "blocked")
        batch = [("x", ("resident", "", [option]))]
        self.assertEqual(veto.outcome(batch, dict(skill="alpha")), "correct")
        self.assertEqual(veto.outcome(batch, dict(skill="alpha", label="v2")), "other_delivery")

    def test_paired_overlay_and_restoration(self):
        row = dict(id="T1", group="single", skill="alpha", query="private input")
        skill = SimpleNamespace(name="alpha")
        state = Mock(rules={}, return_value=SimpleNamespace(allowed=True))

        def targets(query):
            return {"token"}, {"alpha", "beta"}

        router = SimpleNamespace(state=state, catalog=SimpleNamespace(skills=[skill]), _targets=targets)
        option = SimpleNamespace(skill=skill, summary="private summary")

        def batch(router, query, *args):
            tokens, names = router._targets(query)
            self.assertEqual(tokens, {"token"})
            self.assertIn("beta", names)
            if not state.rules:
                result = "select", "", [option]
            elif "alpha" in names or veto.task_model.assess(None, query):
                result = "blocked", "", []
            else:
                result = "none", "", []
            return [(query, result)], 0

        with (patch.object(veto.cooperation, "_batch", batch),
              patch.object(veto.task_model, "assess", return_value=True)):
            report = veto.summary(veto.evaluate(router, [row]))
        self.assertFalse(state.rules)
        self.assertIs(router._targets, targets)
        self.assertEqual(report["available"]["with_model"]["correct"], 1)
        self.assertEqual(report["disabled"]["changes"], [])
        change = dict(id="T1", without_model="none", with_model="blocked")
        self.assertEqual(report["masked"]["changes"], [change])
        self.assertNotIn("private", json.dumps(report))
