"""Cohort and baseline checks. Only synthetic data, no desktop sessions."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import check_policy_contrasts as contrasts
import holdout_deliverables as cohort
import test_quality_v3 as fixtures
import test_render_v3_review as reviews


class DeliverablesCohort(unittest.TestCase):
    def test_postscore_overlay_requires_matching_paired_results(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertEqual(tuple(contrasts.versions(False, root)), tuple(range(6, 12)))
            data, out = root / "tests/quality", root / "reports/v12"
            data.mkdir(parents=True)
            out.mkdir(parents=True)
            name = "acceptance-v12"
            (data / (name + ".sha256")).write_text("a" * 64)
            (data / (name + ".first.json")).write_text(json.dumps(dict(file_sha256="a" * 64)))
            with self.assertRaises(FileNotFoundError):
                contrasts.versions(True, root)
            arm = {"suites": {name: {"total": 300}}}
            pair = dict(file_sha256={name: "b" * 64}, baseline=arm, candidate=arm)
            path = out / "acceptance-first.json"
            path.write_text(json.dumps(pair))
            with self.assertRaises(ValueError):
                contrasts.versions(True, root)
            pair["file_sha256"][name] = "a" * 64
            path.write_text(json.dumps(pair))
            self.assertEqual(contrasts.versions(True, root), (12,))

    def test_distinguish_restricted_offer_from_wrong_substitute(self):
        from skill_engine import cooperation
        router = SimpleNamespace(state=SimpleNamespace(rules={}))
        original = ("demo", "first")
        row = dict(query="Build a sample")
        variants = {original: {}}
        for kind, label, expected in (("single", "second", (1, 0)), ("stale", "second", (0, 1)),
                                      ("stale", "first", (1, 0))):
            result = SimpleNamespace(skill=SimpleNamespace(name="demo"), label=label)
            with patch.object(cooperation, "_batch", return_value=([("q", ("select", "", [result]))], 0)):
                stats = contrasts.observe(router, row, (kind, (original,), ()), variants, details=True)
            self.assertEqual((stats["restricted_offer"], stats["other_offer"]), expected)
            self.assertEqual(stats["unexpected_offer"], 1)
            self.assertFalse(router.state.rules)
            self.assertEqual(variants, {original: {}})

    def test_static_session_boundary_has_no_task_or_policy_hints(self):
        from skill_engine import desktop_session
        seen = []

        def fake(*args):
            def attempt(case):
                seen.append(case)
                return case["id"]
            return attempt

        attempt = cohort.session_driver(fake, desktop_session.session_instructions)()
        original = {"id": "D99", "query": "Prepare the package", "disabled": "demo-disabled"}
        second = dict(original, id="D98", disabled="", context="This project uses example-tool.")
        self.assertEqual(attempt(original), "D99")
        self.assertEqual(attempt(second), "D98")
        self.assertNotIn("context", original)
        boundary = seen[0]["context"]
        self.assertIn("skill guides", boundary)
        self.assertNotIn(original["query"], boundary)
        self.assertNotIn(original["disabled"], boundary)
        self.assertEqual(seen[1]["context"], boundary + "\n\n" + second["context"])
        self.assertEqual(seen[0]["query"], original["query"])
        self.assertEqual(seen[1]["query"], second["query"])

    def test_turns_are_isolated_without_retries(self):
        calls, closed = [], []

        class Client:
            def __init__(self, executable):
                self.process = SimpleNamespace(args=[executable, "app-server"])

            def close(self):
                closed.append(self)

        def driver(client, journal):
            def attempt(case):
                journal.append((case, client))
                if case == 2:
                    raise TimeoutError()
                return case
            return attempt

        initial = Client("app")
        attempt = cohort.fresh_driver(driver, Client)(initial, calls)
        self.assertEqual(attempt(1), 1)
        with self.assertRaises(TimeoutError):
            attempt(2)
        self.assertEqual(attempt(3), 3)
        self.assertEqual([k for k, _ in calls], [1, 2, 3])
        self.assertEqual(len({client for _, client in calls}), 3)
        self.assertEqual(closed, [calls[1][1], calls[2][1]])
        self.assertTrue(all(c.process.args[0] == "app" for c in closed))

    def test_new_claim_and_replay_are_separate(self):
        app = cohort.harness()
        self.assertEqual(app.PRIORS, ("v2", "v3", "v4", "v5", "v6", "v7", "v8", "v9", "v10", "v11"))
        self.assertEqual((app.CURRENT, app.PUBLIC), ("acceptance-v12", "acceptance-v11"))
        helper = fixtures.Pair()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        for name in ("quality_v4.py", "holdout.py", "holdout_deliverables.py"):
            shutil.copyfile(Path(__file__).with_name(name), helper.data.parent / name)
        helper.freeze(app.CURRENT)

        def score(suite, name, expected):
            command = [sys.executable, "-IB", "tests/holdout_deliverables.py", "score", "--suite", suite,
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
        score(app.PUBLIC, "tests/desktop_v12_cases.first.json", 2)

    def test_release_numbers_do_not_change_the_sample(self):
        app = cohort.harness()
        view = app.module("render_v3_review")
        view.CANDIDATES[app.CURRENT] = cohort.RELEASE
        pair, rows = reviews.sample(app.CURRENT, prompt="rc1 rc2 rc10 rc11 <tag>")
        data = view.build(pair, rows, suite=app.CURRENT)
        with reviews.review_files(view, app.CURRENT, pair, rows):
            html = cohort.page(view, app.CURRENT, data)
        saved = html.split('id="evidence">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(saved), data)
        self.assertIn("['rc10','rc11']", html)
        self.assertEqual(reviews.links(html), ["acceptance-first.json", "../../tests/quality/acceptance-v12.json"])
        self.assertNotRegex(html.replace(saved, ""), r"rc1(?!\d)")


if __name__ == "__main__":
    unittest.main()
