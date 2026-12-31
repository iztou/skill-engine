from pathlib import Path
import sqlite3
import tempfile
import unittest
from importlib.util import find_spec

from skill_engine import Router, Skill, State
from skill_engine.service import validate
from skill_engine.semantic import SemanticIndex, verify
from skill_engine.sections import split_guide

MODEL = Path(__file__).resolve().parents[1] / ".models/mini"


class Fixture:
    skills = (Skill("a", "sailor"), Skill("b", "orchard"), Skill("c", "chef"))

    def read(self, uid, file, lines):
        return {"content": uid}


class Scores:
    def __init__(self, scores):
        self.scores = scores

    def similarities(self, skills, query):
        return dict(zip([s.id for s in skills], self.scores))


class HybridTests(unittest.TestCase):
    def test_policy_wins(self):
        def state(s):
            return State("disabled", "denied") if s.id == "a" else State()
        r = Router(Fixture(), state, semantic=Scores([0.9, 0.7, 0.4]))
        self.assertEqual(r.route("ocean", read=True)["decision"], "blocked")
        self.assertEqual(r.search("ocean")["matches"][0]["name"], "orchard")
        self.assertEqual(r.route("orchard", read=True)["document"]["content"], "b")

    def test_uncertain(self):
        for scores, expected in [([0.38, 0.32, 0.18], "none"), ([0.73, 0.7, 0.3], "ambiguous")]:
            r = Router(Fixture(), semantic=Scores(scores))
            result = r.route("ocean", read=True, limit=1)
            self.assertEqual(result["decision"], expected)
            self.assertNotIn("document", result)

    def test_selected(self):
        result = Router(Fixture(), semantic=Scores([0.75, 0.4, 0.3])).route("ocean", True)
        self.assertEqual(result["document"]["content"], "a")
        self.assertEqual(result["reason"], "semantic")

    def test_invalid_params(self):
        for action, params in [("load", {"name": 12}), ("route", {"query": "a", "read": "no"}),
                               ("route", {"query": "a", "limit": True}), ("search", {}),
                               ("search", {"query": "x", "home": "."}), ("doctor", {"agent": "x"}),
                               ("search", {"query": "x" * 8193}), ("load", {"name": "\x00"}),
                               ("other", {})]:
            with self.assertRaises(ValueError):
                validate(action, params)

    def test_digest(self):
        with self.assertRaises(ValueError):
            verify(Path(__file__), "0" * 64)


@unittest.skipUnless((MODEL / "model_quantized.onnx").exists() and find_spec("onnxruntime")
                     and find_spec("tokenizers"), "requires local model and extras")
class LocalModelTests(unittest.TestCase):
    def test_section_vectors_are_bounded_and_memory_only(self):
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d)
            engine = SemanticIndex(MODEL, cache)
            pages = split_guide("## Weather\nAn afternoon storm.\n## Schedule\nTomorrow's meetings.")
            first = engine.page_similarities(pages, "Will it rain this evening?")
            self.assertEqual(len(first), 2)
            self.assertGreater(first[0], first[1])
            other = engine.page_similarities(pages, "What is on the calendar?")
            self.assertGreater(other[1], other[0])
            self.assertEqual(len(engine.page_vectors), 1)
            for n in range(26):
                engine.page_similarities(split_guide(f"## Updated guide\nRevision {n}"), "calendar")
            self.assertLessEqual(len(engine.page_vectors), 24)
            self.assertEqual(engine.page_similarities(pages, "Will it rain this evening?"), first)
            db = sqlite3.connect(cache / "mini-v1.sqlite")
            self.addCleanup(db.close)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM vectors").fetchone()[0], 0)

    def test_incremental(self):
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d)
            engine = SemanticIndex(MODEL, cache)
            skills = [Skill("a", "place", "navigation on the sea"),
                      Skill("b", "weather", "weather forecast for a mountain trip")]
            phrase = "weather on my next trip"
            before = engine.similarities(skills, phrase)
            self.assertGreater(before["b"], before["a"])
            count = engine.encoded
            self.assertEqual(before, engine.similarities(skills, phrase))
            self.assertEqual(count, engine.encoded)
            skills[0] = Skill("a", "place", "how to prepare coffee at home")
            self.assertNotEqual(engine.similarities(skills, phrase)["a"], before["a"])
            self.assertEqual(engine.encoded, count + 1)
            other = SemanticIndex(MODEL, cache)
            self.assertEqual(other.similarities(skills[1:], phrase), {"b": before["b"]})
            self.assertEqual(other.encoded, 0)
            db = cache / "mini-v1.sqlite"
            self.assertNotIn(phrase.encode(), db.read_bytes())
            conn = sqlite3.connect(db)
            with conn:
                conn.execute("update vectors set vector=x'00'")
            conn.close()
            self.assertEqual(SemanticIndex(MODEL, cache).similarities(skills[1:], phrase)["b"], before["b"])

    def test_semantic_positives_and_controls(self):
        engine = SemanticIndex(MODEL)
        class Catalog:
            skills = (Skill("a", "email-drafter", "business correspondence"),
                      Skill("b", "meeting-notes", "meeting minutes"))
        router = Router(Catalog(), semantic=engine)
        self.assertEqual(router.route("帮我写一封给客户致歉的邮件")["selected"], "email-drafter")
        for q in ("帮我预约周一的会议室", "明天穿什么", "请把这封道歉信翻译成英文"):
            self.assertEqual(router.route(q)["decision"], "none")
