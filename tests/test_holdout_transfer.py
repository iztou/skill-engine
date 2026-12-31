"""Cohort and baseline checks. Only synthetic data, no desktop sessions."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import holdout_transfer as cohort
import test_quality_v3 as fixtures
import test_render_v3_review as reviews


class TransferCohort(unittest.TestCase):
    def test_new_claim_and_replay_are_separate(self):
        app = cohort.harness()
        self.assertEqual(app.PRIORS, ("v2", "v3", "v4", "v5", "v6", "v7", "v8", "v9", "v10", "v11", "v12", "v13", "v14"))
        self.assertEqual((app.CURRENT, app.PUBLIC), ("acceptance-v15", "acceptance-v13"))
        helper = fixtures.Pair()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        for name in ("quality_v4.py", "holdout.py", "holdout_deliverables.py", "holdout_transfer.py"):
            shutil.copyfile(Path(__file__).with_name(name), helper.data.parent / name)
        helper.freeze(app.CURRENT)

        def score(suite, name, expected):
            command = [sys.executable, "-IB", "tests/holdout_transfer.py", "score", "--suite", suite,
                       "--baseline", ".", "--lexical", "--home", ".", "--out", name, "--check"]
            child = subprocess.run(command, cwd=helper.root, text=True, capture_output=True,
                                   env=dict(os.environ, FAKE_DELIVERIES="0"))
            self.assertEqual(child.returncode, expected, child.stderr)
            self.assertNotIn("Traceback", child.stderr)
            self.assertEqual((helper.root / name).exists(), expected == 0)

        score(app.CURRENT, "one", 0)
        score(app.CURRENT, "two", 2)
        helper.freeze(app.PUBLIC, fixtures.fake.fixture()[::-1])
        score(app.PUBLIC, "replay", 0)
        (helper.data / (app.CURRENT + ".first.json")).unlink()
        score(app.CURRENT, "reuse", 2)
        score(app.PUBLIC, "tests/desktop_v15_cases.first.json", 2)

    def test_release_numbers_do_not_change_the_sample(self):
        app = cohort.harness()
        view = app.module("render_v3_review")
        view.CANDIDATES[app.CURRENT] = cohort.RELEASE
        pair, rows = reviews.sample(app.CURRENT, prompt="rc1 rc2 rc13 rc14 <tag>")
        data = view.build(pair, rows, suite=app.CURRENT)
        with reviews.review_files(view, app.CURRENT, pair, rows):
            html = cohort.page(view, app.CURRENT, data)
        saved = html.split('id="evidence">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(saved), data)
        self.assertIn("['rc13','rc14']", html)
        self.assertEqual(reviews.links(html), ["acceptance-first.json", "../../tests/quality/acceptance-v15.json"])
        self.assertNotRegex(html.replace(saved, ""), r"rc1(?!\d)")


if __name__ == "__main__":
    unittest.main()
