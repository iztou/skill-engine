"""Route-level context accounting, without a live agent or skill library."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from skill_engine.events import Events


class UsageTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.events = Events(self.root)

    def add(self, trace="a" * 64, skill="manual"):
        # Source size includes frontmatter. Baselines instead include the context wrapper.
        if trace:
            src = 20_000
            usage = dict(injected_bytes=1200, baseline_bytes=19_000, legacy_bytes=12_000,
                         part_count=10, initial_parts=[2, 9], trace=trace)
        else:
            src = 3100
            usage = dict(injected_bytes=2900, baseline_bytes=2900, legacy_bytes=2900,
                         part_count=0, initial_parts=[], trace="")
        result = dict(decision="select", selected=skill, reason="intent", retrieval="hybrid",
                      document=dict(bytes=src, content="private-guide", source="/private-path"),
                      matches=[dict(score=85, summary="private-summary")])
        return self.events.add("codex", "desktop", result, 11, "private-question", usage=usage)

    def test_repeated_pages_index_and_retried_delivery(self):
        trace = "a" * 64
        event_id = self.add(trace)
        for n, (part, size) in enumerate([("3", 810), ("index", 231), ("index:4", 17),
                                          ("3", 810), ("2", 620)], 1):
            # Receiving the same receipt twice is different from re-reading the same part.
            for _ in range(2):
                self.events.add_read(trace, part, size, f"{n:032x}")
        rec = Events(self.root).page()["items"][0]
        self.assertEqual((rec["id"], rec["bytes"]), (event_id, 20_000))
        u = rec["usage"]
        self.assertEqual((u["part_count"], u["initial_parts"]), (10, [2, 9]))
        self.assertCountEqual([(r["part"], r["bytes"]) for r in u["reads"]],
                              [("3", 810), ("index", 231), ("index:4", 17), ("3", 810), ("2", 620)])
        self.assertTrue(all(r["ts"] >= rec["ts"] for r in u["reads"]))
        self.assertEqual((u["extra_count"], u["extra_bytes"], u["total_bytes"]), (5, 2488, 3688))
        self.assertEqual((u["saved_bytes"], u["saved_pct"]), (15_312, 80.59))
        stats = self.events.stats()
        self.assertEqual((stats["total"], stats["hits"], stats["reads"]), (1, 1, 1))
        self.assertEqual(stats["usage"]["extra_count"], 5)

    def test_same_skill_parallel_calls_are_isolated(self):
        # Even the same version can be loaded in two sessions at the same time.
        traces = ["b" * 64, "c" * 64]
        ids = [self.add(t) for t in traces]
        def submit(i):
            k = i % 2
            self.events.add_read(traces[k], str(k+4), 50 + k, f"{i+1:032x}")

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(submit, list(range(16)) * 2))
        for k in range(2):
            page = self.events.page(skill="manual", limit=1, offset=1-k)
            rec = page["items"][0]
            self.assertEqual((page["total"], rec["id"]), (2, ids[k]))
            self.assertEqual(rec["usage"]["extra_bytes"], 8 * (50+k))
            self.assertEqual([x["part"] for x in rec["usage"]["reads"]], [str(k+4)] * 8)
        self.assertEqual(self.events.stats()["usage"]["extra_bytes"], 808)

    def test_historical_and_other_source_reads_remain_unmeasured(self):
        for agent, source in (("codex", "desktop"), ("codex", "debug"), ("pi", "hook")):
            self.events.add(agent, source, dict(decision="select", selected="old",
                            document=dict(bytes=9876)), 3, "query")
        self.assertTrue(all(row.get("usage") is None for row in self.events.page()["items"]))
        self.assertIsNone(self.events.stats()["usage"]["saved_pct"])
        self.add()
        self.add("", "quick")
        res = self.events.stats()
        self.assertEqual((res["total"], res["reads"], res["bytes"]), (5, 5, 3*9876 + 23_100))
        u = res["usage"]
        self.assertEqual((u["count"], u["segmented"]), (2, 1))
        self.assertEqual((u["source_bytes"], u["baseline_bytes"], u["legacy_bytes"]),
                         (23_100, 21_900, 14_900))
        self.assertEqual((u["injected_bytes"], u["extra_bytes"], u["total_bytes"]), (4100, 0, 4100))
        self.assertEqual(u["saved_bytes"], 17_800)
        self.assertEqual(u["saved_pct"], round(100 * 17_800 / 21_900, 2))
        self.assertEqual(self.events.stats(agent="pi")["usage"]["count"], 0)
        self.assertEqual(self.events.stats(source="debug")["usage"]["count"], 0)
        full = self.events.page(skill="quick")["items"][0]["usage"]
        self.assertEqual((full["part_count"], full["initial_parts"], full["saved_bytes"]), (0, [], 0))

    def test_extra_bytes_can_exceed_the_baseline(self):
        self.add()
        for n in range(1, 7):
            self.events.add_read("a" * 64, "3", 3000, f"{n:032x}")
        for u in (self.events.page()["items"][0]["usage"], self.events.stats()["usage"]):
            self.assertEqual(u["total_bytes"], 19_200)
            self.assertEqual(u["saved_bytes"], -200)
            self.assertEqual(u["saved_pct"], -1.05)

    def test_read_after_midnight_belongs_to_original_route(self):
        day = datetime(2026, 2, 15)
        with patch("skill_engine.events.time.time", return_value=(day-timedelta(seconds=1)).timestamp()):
            self.add()
        with patch("skill_engine.events.time.time", return_value=day.timestamp()):
            self.add("", "today")
            self.events.add_read("a" * 64, "3", 101, "d" * 32)
            self.assertEqual(self.events.stats(days=1)["usage"]["extra_bytes"], 0)
            self.assertEqual(self.events.stats(days=2)["usage"]["extra_bytes"], 101)
            yesterday = self.events.page(days=2, skill="manual")["items"][0]
            self.assertEqual(yesterday["usage"]["reads"][0]["ts"], day.timestamp())

    def test_private_payload_and_opaque_reference_do_not_leak(self):
        trace = "deadcafe" * 8
        self.add(trace)
        self.events.add_read(trace, "3", 333, "e" * 32)
        public = json.dumps([self.events.page(), self.events.stats()]).encode()
        with closing(sqlite3.connect(self.events.path)) as db:
            stored = "\n".join(db.iterdump()).encode()
        for raw in (public, stored):
            self.assertNotIn(b"private-", raw)
            self.assertNotIn(trace.encode(), raw)
        self.assertNotIn(b'"trace"', public)
        self.assertNotIn(b'"receipt"', public)

    def test_retention_drops_supplements_with_their_route(self):
        with patch("skill_engine.events.KEEP", 2):
            self.add()
            self.events.add_read("a" * 64, "3", 111, "d" * 32)
            self.add("b" * 64)
            self.events.add_read("b" * 64, "4", 222, "e" * 32)
            self.add("", "quick")
        store = Events(self.root)
        self.assertEqual(store.page()["total"], 2)
        self.assertEqual(store.stats()["usage"]["extra_bytes"], 222)
        with closing(sqlite3.connect(store.path)) as db:
            self.assertEqual(list(db.execute("PRAGMA foreign_key_check")), [])

    def test_implementation_drilldown_is_exact_and_unknown_filters_are_rejected(self):
        keys = [("", ""), ("Remote", ""), ("Remote", "A"), ("Other", "A")]
        for provider, label in keys:
            self.events.add("codex", "desktop", dict(decision="select", selected="manual",
                            document=dict(bytes=200), origin=dict(provider=provider, label=label)),
                            0, "", usage=dict(injected_bytes=260, baseline_bytes=260, legacy_bytes=260,
                                              part_count=0, initial_parts=[], trace=""))
        groups = self.events.stats()["usage"]["skills"]
        self.assertEqual(len(groups), 4)
        for g in groups:
            rows = self.events.page(loading="measured", skill=g["name"], provider=g["provider"], label=g["label"])
            self.assertEqual(rows["total"], g["count"])
        self.assertEqual(self.events.page(label="A")["total"], 2)
        with self.assertRaises(ValueError):
            self.events.page(loading="unknown")
