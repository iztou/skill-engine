"""Synthetic batches and checkouts only. Never open real v4 inputs or start a desktop."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(HERE.parent)]

import quality_v4 as quality
import replay_desktop_v4 as desktop
import test_desktop_v3 as desktop_fixtures
import test_quality_v3 as paired_fixtures


class Pair(unittest.TestCase):
    def setUp(self):
        # Reuse v3's synthetic checkout and generate a distinct code fingerprint.
        self.fixture = paired_fixtures.Pair()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root, self.data = self.fixture.root, self.fixture.data
        self.claim = self.data / "acceptance-v4.first.json"
        shutil.copyfile(HERE / "quality_v4.py", self.data.parent / "quality_v4.py")
        baseline = self.root / "before/skill_engine"
        shutil.copytree(self.root / "skill_engine", baseline)
        (baseline / "baseline.py").write_text("# separate checkout\n")

    def invoke(self, name, *, suite=quality.V4, errors=2, status=0):
        out = self.root / name
        proc = subprocess.run(
            [sys.executable, "-I", "-B", "tests/quality_v4.py", "--suite", suite,
             "--baseline", "before", "--candidate", ".", "--workspace", ".console", "--home", ".",
             "--model", ".models/mini", "--out", str(out), "--check"],
            cwd=self.root, text=True, capture_output=True,
            env=dict(os.environ, SKILL_ENGINE_PROFILE="stable", FAKE_DELIVERIES=str(errors)),
        )
        self.assertEqual(proc.returncode, status, proc.stderr)
        output = out.read_text() if out.is_file() else ""
        for token in (str(self.root), "private-", "hidden-query-", "Traceback"):
            self.assertNotIn(token, proc.stdout + proc.stderr + output)
        return json.loads(output) if output else None

    def test_public_regression_matches_every_v3_measurement_and_allows_repeats(self):
        self.fixture.freeze(quality.V3)
        proc = self.fixture.invoke(errors=2)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        before = json.loads(self.fixture.out.read_bytes())
        marker = self.data / "acceptance-v3.first.json"
        saved = marker.read_bytes()
        for name in ("first.json", "second.json"):
            after = self.invoke(name, suite=quality.V3)
            self.assertNotEqual(after["baseline"]["code_sha256"], after["candidate"]["code_sha256"])
            for role in ("baseline", "candidate"):
                self.assertEqual(after[role]["suites"], before[role]["suites"])
                self.assertEqual(after[role]["profile"], "next")
            self.assertEqual(after["diagnostics"], before["diagnostics"])
            self.assertEqual(after["comparison"], before["comparison"])
        self.assertEqual(marker.read_bytes(), saved)
        self.assertFalse(self.claim.exists())

    def test_public_run_cannot_write_a_missing_pin_or_first_claim(self):
        self.fixture.freeze(quality.V3)
        for name in ("quality/acceptance-v2.first.json", "quality/acceptance-v4.sha256",
                     "quality/acceptance-v4.first.json", "desktop_v4_cases.first.json"):
            self.invoke("tests/" + name, suite=quality.V3, status=2)
            self.assertFalse((self.root / "tests" / name).exists())

    def test_gate_failure_keeps_first_evidence(self):
        digest = self.fixture.freeze(quality.V4)
        report = self.invoke("pair.json", errors=3, status=1)
        self.assertEqual(json.loads(self.claim.read_bytes()), dict(
            file_sha256=digest, corpus_sha256=report["corpus_sha256"][quality.V4]))
        for role in ("baseline", "candidate"):
            saved = report[role]["suites"][quality.V4]
            self.assertEqual(saved["total"], 300)
            self.assertEqual(saved["negative"]["deliveries"], 3)
            self.assertEqual(saved["gate"]["maximum_unnecessary_deliveries"], 2)
            self.assertFalse(saved["release_passed"])
        self.invoke("retry.json", status=2)
        self.assertFalse((self.root / "retry.json").exists())
        self.assertFalse((self.data / "acceptance-v3.first.json").exists())

    def test_wrong_pin_distribution_and_reuse_rejected_before_dispatch(self):
        self.fixture.freeze(quality.V4)
        path = self.data / "acceptance-v4.json"
        pin = path.with_suffix(".sha256")
        pin.write_text(pin.read_text().replace(quality.V4, quality.V3))
        self.invoke("bad.json", status=2)
        self.fixture.freeze(quality.V4, paired_fixtures.fake.fixture()[:-1])
        self.invoke("bad.json", status=2)
        self.fixture.freeze(quality.V4)
        for prior in (quality.V2, quality.V3):
            self.fixture.freeze(prior)
            self.invoke("bad.json", status=2)
            self.fixture.freeze(prior, paired_fixtures.fake.fixture()[::-1])
            self.invoke("bad.json", status=2)
            for suffix in (".sha256", ".json"):
                (self.data / (prior + suffix)).unlink()
        self.assertFalse(self.claim.exists())
        self.assertFalse((self.root / "bad.json").exists())
        self.assertTrue(self.invoke("valid.json")["candidate"]["suites"][quality.V4]["release_passed"])

    def test_worker_failure_consumes_first_attempt_without_leaking_its_exception(self):
        self.fixture.freeze(quality.V4)
        (self.root / "skill_engine/cooperation.py").write_text("raise ValueError('private-token')\n")
        self.invoke("errored.json", status=2)
        self.assertTrue(self.claim.is_file())
        self.invoke("retry.json", status=2)
        self.assertFalse((self.root / "retry.json").exists())


class Desktop(desktop_fixtures.Synthetic):
    """Run the complete v3 recovery and delivery contract through the v4 entry."""

    def setUp(self):
        super().setUp()
        self.v3 = desktop
        self.enterContext(patch.object(desktop, "HERE", self.root))
        self.enterContext(patch.object(desktop.v2, "Client", side_effect=AssertionError("no app server")))
        self.enterContext(patch.object(desktop.v2.bridge, "create_slot", side_effect=AssertionError("no slot")))

    def freeze(self):
        path = self.root / "desktop_v4_cases.json"
        path.write_text(json.dumps(self.rows))
        digest = sha256(path.read_bytes()).hexdigest()
        path.with_suffix(".sha256").write_text(f"{digest}  {path.name}\n")
        return path

    def test_smoke_cannot_claim_a_formal_run_via_out(self):
        for name in ("desktop_v3_cases.first.json", "desktop_v4_cases.first.json"):
            with self.assertRaises(ValueError):
                self.run_batch(smoke=True, out=self.root / name)
            self.assertFalse((self.root / name).exists())
        self.assertFalse(self.calls)

    def test_no_v3_batch_or_claim_reuse(self):
        path = self.freeze()
        prior = self.root / "desktop_v3_cases.json"
        prior.write_bytes(path.read_bytes())
        pin = prior.with_suffix(".sha256")
        pin.write_text(sha256(prior.read_bytes()).hexdigest())
        marker = self.root / "desktop_v3_cases.first.json"
        marker.write_text("reserved")
        claim = self.root / "desktop_v4_cases.first.json"
        for reverse in (False, True):
            if reverse:
                self.rows.reverse()
                self.freeze()
            with self.assertRaises(ValueError):
                self.run_batch()
        self.assertFalse(self.calls)
        self.assertFalse(claim.exists())
        self.rows[0]["query"] += " new"
        self.freeze()
        report = self.run_batch()
        self.assertEqual(json.loads(claim.read_bytes()), dict(frozen=report["frozen"], attempted=0))
        self.assertEqual(marker.read_text(), "reserved")
        self.assertEqual(report["archived"], 36)
        self.assertTrue(report["gate"]["passed"])


if __name__ == "__main__":
    unittest.main()
