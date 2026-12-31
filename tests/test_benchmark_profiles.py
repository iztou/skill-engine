"""No model or private catalog is needed to validate the benchmark protocol."""
import json
import os
import unittest
from unittest.mock import patch

import benchmark_profiles as bench
import test_cooperation as demo


class Benchmark(unittest.TestCase):
    def test_paired_public_batch_is_deterministic_and_not_policy_simulation(self):
        rows = bench.public_batch()
        self.assertEqual(len(rows), 240)
        self.assertEqual(rows, bench.public_batch())
        self.assertEqual(len({r["query"].strip().casefold() for r in rows}), 240)
        self.assertEqual({r["suite"] for r in rows}, {"regression", "blind", "acceptance"})
        self.assertFalse(any(r.get("stale") or r.get("disabled") for r in rows))
        self.assertEqual(bench.order(0), bench.order(1)[::-1])
        self.assertEqual(bench.order(0), bench.order(2))

    def test_threshold_requires_both_regressions_strictly(self):
        self.assertFalse(bench.comparison(100, 120)["investigate"])
        self.assertFalse(bench.comparison(150, 179)["investigate"])
        self.assertFalse(bench.comparison(50, 70)["investigate"])
        self.assertTrue(bench.comparison(100, 120.01)["investigate"])
        self.assertEqual(bench.distribution(range(1, 21)), dict(n=20, median=10.5, p95=19))

    def test_output_contains_numbers_but_never_task_or_reference_text(self):
        row = dict(first_ms=20, round_ms=40, initial_bytes=100, summary_bytes=100, extra_bytes=30,
                   query="private-query", reference="private-reference", choices=1, pages=1)
        result = bench.summary([row])
        self.assertNotIn("private-", json.dumps(result))
        self.assertEqual(result["round_with_both_ms"]["n"], 1)
        self.assertEqual(result["initial_bytes"], 100)
        self.assertEqual(result["extra_bytes"], 30)

    def test_script_selects_first_candidate_then_one_actual_missing_page(self):
        from skill_engine import desktop_session

        service = demo.host(self)
        self.enterContext(patch.dict(os.environ, HOME=str(service.home), CODEX_HOME=str(service.home / ".codex")))
        body = "\n".join(f"# Part {n}\n" + "材" * 580 for n in range(1, 9))
        demo.library(service.home, **{"coating-check": body, "foil-check": body})
        service.agent, service.source, service.project = "codex", "desktop", bench.ROOT
        host = desktop_session.connect(service, "synthetic-test-session")
        row, event_id = bench.timed(host, True, demo.Selection.question, 0)
        self.assertGreater(event_id, 0)
        self.assertEqual((row["choices"], row["pages"]), (1, 1))
        self.assertEqual(row["summary_bytes"], row["initial_bytes"])
        self.assertEqual(row["extra_bytes"], row["choice_bytes"] + row["page_bytes"])
        self.assertEqual((row["initial_confirmed"], row["read_confirmed"]), (1, 2))
        log = service.workspace.events.page()["items"][0]["cooperation"]
        self.assertEqual(log["extra_bytes"], row["extra_bytes"])
        self.assertEqual(log["groups"][0]["candidates"][0]["status"], "selected")
        self.assertTrue(all(type(n) in (float, int) for n in row.values()))
