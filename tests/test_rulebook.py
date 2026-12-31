"""Shipped rules must be validated, versioned, and independent of user input."""

from copy import deepcopy
from unittest import TestCase

from skill_engine import rulebook, retrieval, variant_rules


class Rules(TestCase):
    def test_stable_import_is_lossless(self):
        self.assertEqual(len(variant_rules.RULES), 25)
        self.assertEqual(set(variant_rules.TASKS), set(variant_rules.RULES))
        self.assertEqual(retrieval.query_parts("给 pixijs 添加粒子")[1], {"pixijs-scene-particle-container"})
        self.assertIn("router", retrieval.query_parts("路由")[0])
        self.assertEqual(rulebook.fingerprints()["intents"][:12], "62dee28a8c6b")
        self.assertEqual(rulebook.fingerprints()["implementations"][:12], "d4086025645e")

    def test_invalid_intents_rejected(self):
        source = rulebook.load("intents")
        for bad in (
            dict(schema=True),
            dict(schema=2),
            dict(extra=False),
            dict(patterns={"x": [[]]}),
            dict(patterns={"x": [["["]]}),
            dict(patterns={"x": [["a*"]]}),
            dict(patterns={"a/b": [["abc"]]}),
            dict(ignore=["x", "x"]),
            dict(hints={"x": {}}),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                rulebook.intents(dict(source, **bad))
        with self.assertRaises(ValueError):
            rulebook.load("../../settings")
        with self.assertRaises(ValueError):
            rulebook.parse('{"schema": 1,"schema": 1}')

    def test_invalid_implementations_rejected(self):
        data = rulebook.load("implementations")
        for field, invalid in [
            ("provider", ""),
            ("label", ""),
            ("phrases", "a||b"),
            ("marker", ""),
            ("agents", "../not-an-agent"),
            ("requires", "bin/tool"),
            ("suffix", "/../tmp"),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                tmp = deepcopy(data)
                tmp["families"]["openbot-export"]["rules"][0][field] = invalid
                rulebook.families(tmp, variant_rules.Rule)
        tmp = deepcopy(data)
        rev = tmp["families"]["openbot-export"]["rules"]
        rev.append(rev[0])
        with self.assertRaises(ValueError):
            rulebook.families(tmp, variant_rules.Rule)
