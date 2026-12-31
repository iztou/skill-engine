"""Exercise the public routing demo without site packages or a user catalog."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

DEMO = Path(__file__).resolve().parents[1] / "examples/demo"


class DemoEvaluation(unittest.TestCase):
    def test_offline_command_routes_four_tasks_and_skips_two_without_leaving_state(self):
        with TemporaryDirectory() as temp:
            result = subprocess.run(
                [sys.executable, "-I", "-S", "-B", DEMO / "evaluate.py"],
                cwd=temp, env=dict(HOME=temp, TMPDIR=temp, SKILL_ENGINE_PROFILE="next"),
                text=True, capture_output=True, timeout=20,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(list(Path(temp).iterdir()), [])
        report = json.loads(result.stdout)
        self.assertEqual((report["correct"], report["total"]), (6, 6))
        self.assertEqual((report["false_triggers"], report["no_skill_count"]), (0, 2))
        self.assertEqual(
            {case["id"]: (case["decision"], case["selected"]) for case in report["cases"]},
            {
                "release": ("select", "release-notes"),
                "migration": ("select", "upgrade-guide"),
                "review": ("select", "change-review"),
                "crash": ("select", "bug-report"),
                "translation": ("none", None),
                "arithmetic": ("none", None),
            },
        )

    def test_scoring_detects_a_missed_skill_and_an_unwanted_selection(self):
        from examples.demo.evaluate import evaluate

        with TemporaryDirectory() as temp:
            library = Path(temp)
            guide = library / "release-notes"
            guide.mkdir()
            (guide / "SKILL.md").write_text("---\nname: release-notes\n---\n# Release notes\n")
            report = evaluate(library, [
                ("missing", "Private crash details for a bug report", "bug-report"),
                ("unexpected", "release-notes", None),
            ])
        self.assertNotIn("Private crash details", json.dumps(report))
        self.assertEqual((report["correct"], report["total"]), (0, 2))
        self.assertEqual((report["false_triggers"], report["no_skill_count"]), (1, 1))
        self.assertEqual([row["selected"] for row in report["cases"]], [None, "release-notes"])
