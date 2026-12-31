"""Optional local evidence must never become authority to deliver a skill."""
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from skill_engine import Router, Skill, State
from skill_engine.retrieval import routing_profile
from skill_engine.semantic import SemanticIndex
from skill_engine.subtasks import split

MODEL = Path(__file__).resolve().parents[1] / ".models/mini"


class Votes:
    def __init__(self):
        self.queries = 0
        self.scores = {"foil-check": .65, "coating-check": .51}
        self.support = .45

    def action_scores(self, query):
        self.queries += 1
        return self.scores

    def similarities(self, skills, query):
        return {s.id: self.support if s.name == "foil-check" else .1 for s in skills}


class Corroboration(unittest.TestCase):
    def setUp(self):
        self.enterContext(routing_profile("next"))
        self.votes = Votes()
        self.names = ("foil-check", "coating-check", "email-drafter")
        self.catalog = SimpleNamespace(skills=[Skill(n, n) for n in self.names])
        self.router = Router(self.catalog, lambda s:State("resident"), semantic=self.votes)
        self.text = "Inspect this wrapper for a pinhole."

    def test_requires_action_support_and_margin(self):
        self.assertEqual(self.router.route(self.text).get("selected"), "foil-check")
        self.votes.support = .37
        self.assertEqual(self.router.route(self.text)["decision"], "none")
        self.votes.support = .45
        for scores in ((.599, .4), (.63, .59), (.61, .61)):
            self.votes.scores = dict(zip(self.names, scores))
            self.assertEqual(self.router.route(self.text)["decision"], "none")
        self.votes.scores = {"absent": .9, "foil-check": .72}
        self.assertEqual(self.router.route(self.text)["decision"], "none")

    def test_evidence_does_not_replace_explicit_or_literal_requests(self):
        for text, selected in (("coating-check", "coating-check"), ("Use $coating-check to inspect a wrapper", "coating-check"),
                               ("Repeat 'inspect this wrapper for a pinhole' exactly.", None),
                               ("Write an email about the wrapper.", "email-drafter")):
            self.assertEqual(self.router.route(text).get("selected"), selected)
        with routing_profile("stable"):
            self.assertEqual(self.router.route(self.text)["decision"], "none")
        self.assertEqual(self.votes.queries, 0)

    def test_independent_goal_can_be_found_and_blocked_before_sibling_selection(self):
        router = Router(self.catalog, lambda s:State("disabled" if s.name == "foil-check" else "resident"),
                        semantic=self.votes)
        tasks = split(router, self.text + " Also write an email to the buyer.")
        self.assertEqual([router.route(t.text)["decision"] for t in tasks], ["blocked", "resident"])
        self.assertFalse(router.route(self.text)["matches"])


@unittest.skipUnless((MODEL / "model_quantized.onnx").exists() and find_spec("onnxruntime")
                     and find_spec("tokenizers"), "requires MiniLM")
class LocalActions(unittest.TestCase):
    def test_batch_vectors_reused_independently_from_catalog_data(self):
        with TemporaryDirectory() as directory:
            index = SemanticIndex(MODEL, Path(directory))
            phrase = "Draft a literature review with scholarly citations."
            scores = index.action_scores(phrase)
            self.assertGreater(len(scores), 90)
            self.assertEqual(max(scores, key=scores.get), "academic-researcher")
            self.assertGreater(scores["academic-researcher"], .60)
            self.assertEqual(index.vectors, {})
            identity = index.action_vectors
            index.similarities([Skill("z", "history")], "old photos")
            self.assertEqual(index.action_scores(phrase), scores)
            self.assertIs(index.action_vectors, identity)
            self.assertNotIn(phrase.encode(), (Path(directory) / "mini-v1.sqlite").read_bytes())
