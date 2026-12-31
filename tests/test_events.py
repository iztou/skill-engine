from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from skill_engine.events import Events, KEEP


class EventTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "private"
        self.events = Events(self.home)

    def add(self, agent="generic", source="hook", decision="select", skill="modeldial", ms=10):
        self.events.add(agent, source, {
            "decision": decision, "reason": "intent", "selected": skill,
            "retrieval": "hybrid", "matches": [{"name": skill, "score": 91, "summary": "secret-summary"}],
            "document": {"bytes": 16, "content": "secret-document", "source": "/secret/path"}
        }, ms, "secret-query 测试")

    def test_privacy_and_blocked(self):
        self.add()
        self.add(decision="blocked", skill="secret-disabled-name")
        blocked, hit = self.events.page()["items"]
        self.assertEqual(blocked["skill"], "")
        self.assertIsNone(blocked["score"])
        self.assertEqual(blocked["bytes"], 0)
        self.assertEqual(hit["query_chars"], len("secret-query 测试"))
        self.assertEqual(hit["score"], 91)
        self.assertEqual(hit["bytes"], 16)
        self.assertEqual(set(hit), {"id", "ts", "agent", "source", "decision", "reason",
                                    "skill", "score", "elapsed_ms", "query_chars", "bytes", "retrieval",
                                    "origin_kind", "provider", "version", "feedback", "expected", "traffic", "critical"})
        self.assertNotIn(b"secret", self.events.path.read_bytes())
        self.assertEqual(self.home.stat().st_mode & 0o077, 0)
        self.assertEqual(self.events.path.stat().st_mode & 0o077, 0)

    def test_pagination_and_filtering(self):
        self.add()
        self.add(agent="pi", decision="resident", skill="sample")
        self.add(agent="pi", source="cli", decision="none")
        self.add(agent="pi", source="cli", decision="ambiguous")
        second = self.events.page(agent="pi", source="cli", limit=1, offset=1)
        self.assertEqual(second["total"], 2)
        self.assertEqual(second["items"][0]["decision"], "none")
        self.assertEqual(self.events.page(agent="pi", skill="sample", decision="resident")["total"], 1)
        self.assertEqual(self.events.page(agent="pi", offset=500)["items"], [])
        self.assertEqual(self.events.page(skill="x' OR 1=1 --")["total"], 0)
        stats = self.events.stats()
        self.assertEqual(stats["hits"], 2)
        self.assertEqual(stats["bytes"], 16)
        self.assertEqual(stats["reads"], 1)
        self.assertEqual(stats["agents"][0], {"name": "pi", "count": 3})
        self.assertEqual(stats["skills"], [{"name": "modeldial", "count": 1}, {"name": "sample", "count": 1}])
        self.assertEqual(self.events.stats(agent="pi", source="cli")["total"], 2)

    def test_empty_and_time_window(self):
        midnight = datetime(2026, 2, 15)
        with patch("skill_engine.events.time.time", return_value=midnight.timestamp()):
            empty = self.events.stats()
            self.assertEqual(empty["total"], empty["avg_ms"])
            self.assertEqual(empty["p95_ms"], 0)
            self.assertEqual(len(empty["daily"]), 7)
            self.add()
        with patch("skill_engine.events.time.time", return_value=(midnight - timedelta(seconds=1)).timestamp()):
            self.add(decision="blocked")
        with patch("skill_engine.events.time.time", return_value=(midnight + timedelta(days=1)).timestamp()):
            self.assertEqual(self.events.page(days=1)["total"], 0)
            self.assertEqual(self.events.page(days=2)["total"], 1)
            self.assertEqual(self.events.page(days=0)["total"], 2)
            self.assertEqual(self.events.stats(days=0)["daily"], [
                {"date": "2026-02-14", "total": 1, "hits": 0},
                {"date": "2026-02-15", "total": 1, "hits": 1},
                {"date": "2026-02-16", "total": 0, "hits": 0}])

    def test_negative_weak_score(self):
        result = {"decision": "none", "reason": "weak_semantic", "matches": [{"score": -0.15}]}
        self.events.add("generic", "http", result, 1, "test")
        self.assertEqual(self.events.page()["items"][0]["score"], -0.15)

    def test_percentile(self):
        for ms in range(1, 21):
            self.add(ms=ms)
        stats = self.events.stats()
        self.assertEqual(stats["avg_ms"], 10.5)
        self.assertEqual(stats["p95_ms"], 19)

    def test_retention(self):
        self.add()
        db = sqlite3.connect(self.events.path)
        try:
            with db:
                db.executemany("""INSERT INTO events
                    (ts,agent,source,decision,reason,skill,score,elapsed_ms,query_chars,bytes,retrieval)
                    SELECT ts,agent,source,decision,reason,skill,score,elapsed_ms,query_chars,bytes,retrieval
                    FROM events WHERE id=1""", [()] * (KEEP - 1))
        finally:
            db.close()
        self.add(agent="last")
        self.assertEqual(self.events.page()["total"], 10_000)
        self.assertEqual(self.events.page(offset=KEEP - 1)["items"][0]["id"], 2)
        self.assertEqual(self.events.page(limit=1)["items"][0]["agent"], "last")

    def test_concurrent_writers(self):
        def record(i):
            event_store = Events(self.home)
            event_store.add("pi", "debug", {"decision": "none", "reason": "no_match"}, i, "abc")
            return event_store.page(limit=200)

        with ThreadPoolExecutor(max_workers=6) as pool:
            pages = list(pool.map(record, range(27)))
        for page in pages:
            self.assertEqual(page["total"], len(page["items"]))
        self.assertEqual(self.events.stats()["total"], 27)

    def test_reject_symlink(self):
        path = self.events.path
        target = path.with_name("other")
        path.rename(target)
        path.symlink_to(target)
        with self.assertRaises(ValueError):
            Events(self.home)
        with self.assertRaises(ValueError):
            self.add()

    def test_bad_parameters(self):
        for kwargs in ({"offset": -1}, {"days": 366}, {"limit": 0}, {"limit": 201},
                       {"agent": None}, {"offset": True}, {"source": "nul\x00"}):
            with self.assertRaises(ValueError):
                self.events.page(**kwargs)
        for ms in (True, float("inf"), -1, float("nan")):
            with self.assertRaises(ValueError):
                self.add(ms=ms)
        self.assertEqual(self.events.page()["total"], 0)
