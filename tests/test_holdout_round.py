"""Exercise the exclusive first-attempt path only on fixtures, never real prompts."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import holdout_round
import test_desktop_v3 as sessions
import test_quality_v3 as fixtures


class Sealed(unittest.TestCase):
    def test_independent_and_public_scores_use_different_inputs_and_claims(self):
        app = holdout_round.harness()
        self.assertEqual(app.PRIORS, ("v2", "v3", "v4", "v5", "v6"))
        self.assertEqual(app.CURRENT, "acceptance-v7")
        helper = fixtures.Pair()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        for name in ("quality_v4.py", "holdout.py", "holdout_round.py"):
            shutil.copyfile(Path(__file__).with_name(name), helper.data.parent / name)

        def score(suite, name, expected):
            command = [sys.executable, "-I", "-B", "tests/holdout_round.py", "score", "--suite", suite,
                       "--baseline", ".", "--lexical", "--home", ".", "--out", name, "--check"]
            child = subprocess.run(command, cwd=helper.root, text=True, capture_output=True,
                                   env=dict(os.environ, FAKE_DELIVERIES="0"))
            self.assertEqual(child.returncode, expected, child.stderr)
            self.assertNotIn("Traceback", child.stderr)
            if expected == 0:
                data = json.loads((helper.root / name).read_bytes())
                self.assertTrue(data["candidate"]["suites"][suite]["release_passed"])

        helper.freeze(app.CURRENT)
        score(app.CURRENT, "attempt", 0)
        score(app.CURRENT, "repeat", 2)
        self.assertFalse((helper.root / "repeat").exists())
        helper.freeze(app.PUBLIC, fixtures.fake.fixture()[::-1])
        score(app.PUBLIC, "public", 0)
        score(app.PUBLIC, "tests/desktop_v7_cases.first.json", 2)
        (helper.data / (app.CURRENT + ".first.json")).unlink()
        score(app.CURRENT, "reused", 2)
        self.assertFalse((helper.root / "reused").exists())


class LiveFixtures(sessions.Synthetic):
    def setUp(self):
        super().setUp()
        self.driver = holdout_round.harness()
        self.v3 = self.driver.desktop()
        self.enterContext(patch.object(self.driver, "HERE", self.root))
        self.enterContext(patch.object(self.v3.v2, "Client", side_effect=AssertionError("no app server")))
        self.enterContext(patch.object(self.v3.v2.bridge, "create_slot", side_effect=AssertionError("no slot")))

    def freeze(self):
        from hashlib import sha256
        path = self.root / ("desktop_" + self.driver.VERSION + "_cases.json")
        path.write_text(json.dumps(self.rows))
        path.with_suffix(".sha256").write_text(sha256(path.read_bytes()).hexdigest() + "\n")
        return path

    def test_reject_reuse_of_latest_desktop_data(self):
        self.freeze()
        (self.root / "desktop_v6_cases.json").write_text(json.dumps(self.rows[::-1]))
        with self.assertRaises(ValueError):
            self.run_batch()
        self.assertFalse(self.calls)
        self.assertFalse((self.root / "desktop_v7_cases.first.json").exists())
