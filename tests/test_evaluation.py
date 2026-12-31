import tempfile
import unittest
from time import monotonic

from skill_engine.evaluation import page, save
from skill_engine.events import Events
from skill_engine.hybrid_runtime import record


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.events = Events(self.enterContext(tempfile.TemporaryDirectory()))
        self.batch = 0

    def start(self):
        self.batch += 1
        self.add("initial")
        first = page(self.events)["items"][0]
        return dict(initial=first["initial"], batch=first["batch"])

    def add(self, action="load_skill", **values):
        failed = values.pop("failed", False)
        record(self.events, "codex", str(self.batch), action, values, "PRIVATE", monotonic(), failed)

    def test_empty_unmarked_and_qualified_zero(self):
        self.assertEqual(page(self.events)["total"], 0)
        turn = self.start()
        self.assertEqual(page(self.events)["items"][0]["state"], "pending")
        save(self.events, **turn, expected=[], passed=False)
        self.assertEqual(page(self.events)["items"][0]["state"], "pending")
        save(self.events, **turn, expected=[], passed=True)
        p = page(self.events)
        self.assertEqual(p["items"][0]["state"], "unneeded")
        self.assertEqual(p["stats"]["reads"], 0)
        self.assertNotIn("PRIVATE", str(p))
        self.assertEqual(page(self.events, agent="pi")["total"], 0)

    def test_multi_target_wrong_variant_and_no_body(self):
        turn = self.start()
        self.add(skill="tool", label="A", parts="2")
        self.add(skill="tool", label="B", failed=True, parts="3")
        self.add(skill="tool", label="B", parts="")
        self.add(skill="tool", label="B", parts="4", saved=32, cached=1)
        save(self.events, **turn, expected=["tool@A","tool@B","other"], passed=True)
        p = page(self.events)
        self.assertEqual(p["items"][0]["missing"], ["tool@B", "other"])
        self.assertEqual(p["stats"]["counts"], dict(missing=1))
        self.assertEqual(p["stats"]["passed"], 1)
        self.assertEqual(p["stats"]["reads"], 1)
        self.assertEqual(p["stats"]["hits"], 0)

    def test_mixed_and_filters(self):
        a = self.start()
        self.add(skill="a", parts="1")
        self.add(skill="a", parts="2", cached=1)
        save(self.events, **a, expected=["a"], passed=True)
        self.start()
        self.add(skill="a", cached=1, parts="3")
        b = self.start()
        self.add(skill="b", parts="5")
        save(self.events, **b, expected=[], passed=True)
        p = page(self.events, state="first")
        self.assertEqual(p["total"], 1)
        self.assertEqual(p["stats"]["counts"], dict(first=1, cached=1, extra=1))
        self.assertEqual((p["stats"]["repeat_hits"],p["stats"]["repeats"]), (1,1))
        self.assertEqual((p["stats"]["hits"],p["stats"]["reads"]), (2,4))
        self.assertEqual(page(self.events, evidence="manual", limit=1, offset=1)["items"][0]["initial"], a["initial"])

    def test_verified_prior_and_locked_results(self):
        a = self.start()
        self.add(skill="guide", parts="2")
        b = self.start()
        args = dict(**b, evidence="executable", passed=True, checks=3, failures=0,
                    elapsed=100, tokens=200, baseline_ms=125, baseline_tokens=123, prior=a["initial"])
        with self.assertRaises(ValueError):
            save(self.events, **args, expected=["other"])
        save(self.events, **args, expected=["guide"])
        p = page(self.events, evidence="executable")
        self.assertEqual(p["items"][0]["state"], "context")
        self.assertEqual(p["stats"]["needed"], 0)
        self.assertEqual(p["stats"]["delta_ms"]["mean"], -25)
        self.assertEqual(p["stats"]["delta_tokens"]["mean"], 77)
        with self.assertRaises(PermissionError):
            save(self.events, **b, passed=False, expected=[])

    def test_validation(self):
        a = self.start()
        for update in [dict(expected=["<html>"]), dict(expected="a"), dict(passed=1),
                       dict(batch="other"), dict(evidence="executable", checks=2, failures=1)]:
            with self.assertRaises(ValueError):
                save(self.events, **(dict(a, passed=True, expected=[]) | update))
        self.assertEqual(page(self.events)["stats"]["judged"], 0)
