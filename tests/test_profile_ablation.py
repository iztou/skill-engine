from types import SimpleNamespace
import unittest

from skill_engine.core import Router, Skill


class Ablation(unittest.TestCase):
    def test_no_lexical_boost_or_fixture_lookup(self):
        from profile_ablation import semantic_only
        class Semantic:
            def similarities(self, skills, q):
                return {s.id: 0.6 if s.name.startswith("thermal") else 0.53 for s in skills}
        r = Router(SimpleNamespace(skills=[Skill(x, x) for x in ("email-drafter", "thermal-kit", "skill-discovery")]),
                   semantic=Semantic())
        hits, intents, similarities = semantic_only(r, "Draft an email")
        self.assertFalse(intents)
        self.assertEqual([score for score, s in hits], [60.0, 53.0])
        self.assertEqual(set(similarities), {"thermal-kit", "email-drafter"})
        self.assertEqual(r.route("email-drafter")["selected"], "email-drafter")
