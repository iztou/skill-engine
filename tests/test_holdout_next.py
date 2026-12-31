"""Only synthetic input is visible to the scoring CLI in these tests."""
import json
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import holdout_next
import test_desktop_v3 as sessions
import test_quality_v3 as fixtures


class Paired(unittest.TestCase):
    def setUp(self):
        self.mock = fixtures.Pair()
        self.mock.setUp()
        self.addCleanup(self.mock.doCleanups)
        self.claim = self.mock.data / "acceptance-v6.first.json"
        for name in ("quality_v4.py", "holdout.py", "holdout_next.py"):
            shutil.copyfile(Path(__file__).with_name(name), self.mock.data.parent / name)

    def score(self, name, status, suite="acceptance-v6"):
        path = self.mock.root / name
        proc = subprocess.run(
            [sys.executable, "-I", "-B", "tests/holdout_next.py", "score", "--suite", suite, "--baseline", ".",
             "--lexical", "--home", ".", "--out", str(path), "--check"],
            cwd=self.mock.root, env=dict(os.environ, FAKE_DELIVERIES="0"), text=True, capture_output=True)
        self.assertEqual(proc.returncode, status, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        if not status:
            return json.loads(path.read_bytes())["candidate"]["suites"][suite]

    def test_first_is_exclusive(self):
        self.mock.freeze("acceptance-v6")
        self.assertTrue(self.score("first", 0)["release_passed"])
        self.assertTrue(self.claim.is_file())
        self.score("again", 2)
        self.assertFalse((self.mock.root / "again").exists())

    def test_reject_reordered_batch_and_collision_with_public_claim(self):
        self.mock.freeze("acceptance-v6")
        self.mock.freeze("acceptance-v5", fixtures.fake.fixture()[::-1])
        self.score("denied", 2)
        for name in ("quality/acceptance-v6.first.json", "desktop_v6_cases.first.json"):
            self.score("tests/" + name, 2, "acceptance-v5")
        self.assertTrue(self.score("public", 0, "acceptance-v5")["release_passed"])
        self.assertFalse(self.claim.exists())


class Desktop(sessions.Synthetic):
    def setUp(self):
        super().setUp()
        self.driver = holdout_next.harness()
        self.v3 = self.driver.desktop()
        self.enterContext(patch.object(self.driver, "HERE", self.root))
        self.enterContext(patch.object(self.v3.v2, "Client", side_effect=AssertionError("no app server")))
        self.enterContext(patch.object(self.v3.v2.bridge, "create_slot", side_effect=AssertionError("no slot")))

    def freeze(self):
        path = self.root / "desktop_v6_cases.json"
        path.write_text(json.dumps(self.rows))
        path.with_suffix(".sha256").write_text(sha256(path.read_bytes()).hexdigest() + "\n")
        return path

    def test_unchanged_or_reordered_preceding_corpus_cannot_claim_a_new_run(self):
        self.freeze()
        (self.root / "desktop_v5_cases.json").write_text(json.dumps(self.rows[::-1]))
        with self.assertRaises(ValueError):
            self.run_batch()
        self.assertFalse(self.calls)
        self.assertFalse((self.root / "desktop_v6_cases.first.json").exists())
        with self.assertRaises(ValueError):
            self.run_batch(smoke=True, out=self.root / "desktop_v6_cases.first.json")
