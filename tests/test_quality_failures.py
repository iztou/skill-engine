"""Check the archived paired evaluation without a model, service or local catalog."""

import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

import quality_eval as gate
import quality_failures as report

HERE = Path(__file__).resolve().parent
SNAPSHOT = HERE / "quality" / "paired-v1.json"


class QualityFailures(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(SNAPSHOT.read_bytes())

    def test_frozen_scores_use_the_existing_judge(self):
        for suite, total, before, after, negative, protected, violations, triggers, regressions in (
            ("blind", 240, 193, 216, 60, 21, 0, 2, ["B068-zh", "B088-en", "B100-en"]),
            ("acceptance", 224, 157, 190, 52, 18, 2, 4, ["A021-en", "A062-en"]),
        ):
            stable, candidate, diff = report.score_pair(self.data, suite)
            self.assertEqual((stable["correct"], stable["policy_violations"]), (before, violations))
            self.assertEqual((candidate["correct"], candidate["total"]), (after, total))
            self.assertEqual((candidate["false_triggers"], candidate["no_skill_count"]), (triggers, negative))
            self.assertEqual((candidate["policy_violations"], candidate["protected_count"]), (0, protected))
            self.assertFalse(candidate["gate"]["passed"])
            self.assertEqual(diff["regressions"], regressions)

    def test_rows_are_paired_by_id_and_cannot_be_dropped(self):
        pair = report.score_pair(self.data, "blind")
        rows = self.data["blind"]
        self.data["blind"] = dict(reversed(rows.items()))
        self.assertEqual(report.score_pair(self.data, "blind"), pair)
        self.data["blind"].pop("B001-zh")
        with self.assertRaises(ValueError):
            report.score_pair(self.data, "blind")

    def test_snapshot_contains_only_public_diagnostics(self):
        self.assertEqual(
            set(self.data),
            {"code_sha256", "frozen", "dev", "regression", "blind", "acceptance"},
        )
        for suite in ("blind", "acceptance"):
            for pair in self.data[suite].values():
                self.assertEqual(set(pair), {"stable", "candidate"})
                for reply in pair.values():
                    self.assertLessEqual(
                        reply.keys(), {"decision", "selected", "origin", "reason", "load_allowed"}
                    )
                    self.assertLessEqual(reply.get("origin", {}).keys(), {"label"})
        self.assertNotRegex(SNAPSHOT.read_text(), r"(/Users/|/home/|\.console/|\.skills-manager/)")

    def test_export_round_trip_rejects_cross_snapshot_comparisons(self):
        reports = []
        for suite in ("blind", "acceptance"):
            old, new, diff = report.score_pair(self.data, suite)
            doc = dict(
                retrieval="hybrid",
                comparison={suite: diff},
                corpus_sha256={suite: gate.fingerprint(gate.cases(suite))},
            )
            for name, profile, result in [("baseline", "stable", old), ("candidate", "candidate", new)]:
                result["cases"][0]["query"] = "unpublished"
                runs = {suite: result}
                if suite == "blind":
                    for key in ("dev", "regression"):
                        totals = self.data[key]
                        runs[key] = dict(correct=totals[profile], total=totals["total"])
                doc[name] = dict(
                    code_sha256=self.data["code_sha256"],
                    catalog_size=12,
                    input_sha256="unpublished",
                    profile=profile,
                    suites=runs,
                )
            reports.append(doc)
        exported = report.archive(*reports, self.data["frozen"])
        self.assertNotIn("catalog_size", exported)
        self.assertEqual(exported, self.data)
        reports[1]["candidate"]["catalog_size"] += 1
        with self.assertRaisesRegex(ValueError, "incompatible"):
            report.archive(*reports, self.data["frozen"])
        reports[1]["candidate"]["catalog_size"] -= 1
        reports[1]["baseline"]["input_sha256"] = "different"
        with self.assertRaises(ValueError):
            report.archive(*reports, self.data["frozen"])
        reports[1]["baseline"]["input_sha256"] = "unpublished"
        reports[1]["corpus_sha256"]["acceptance"] = "wrong"
        with self.assertRaisesRegex(ValueError, "corpus"):
            report.archive(*reports, self.data["frozen"])

    def test_markdown_has_each_candidate_failure_once(self):
        cmd = [sys.executable, "-B", str(HERE / "quality_failures.py")]
        for locale, filename, regression, labels in (
            ("en", "QUALITY_RESULTS.md", "Regression", (
                "False trigger", "Unnecessary clarification", "False block by formatting rule",
                "Incorrect block status", "Unnecessary clarification",
            )),
            ("zh-CN", "QUALITY_RESULTS.zh-CN.md", "退步", (
                "误触发", "多余澄清", "格式规则误拦截", "拦截状态错误", "多余澄清",
            )),
        ):
            with self.subTest(locale=locale):
                rendered = subprocess.check_output([*cmd, "--lang", locale])
                self.assertEqual(rendered, (HERE.parent / filename).read_bytes())
                if locale == "en":
                    self.assertEqual(subprocess.check_output(cmd), rendered)
                self.check_failures(rendered.decode(), regression, labels)

    def check_failures(self, rendered, regression, labels):
        lines = rendered.splitlines()
        rows = [line for line in lines if re.match(r"^\| [AB]\d{3}-(en|zh) \|", line)]
        self.assertEqual(len(rows), 58)
        for suite in ("blind", "acceptance"):
            _, candidate, diff = report.score_pair(self.data, suite)
            for case in candidate["cases"]:
                if case["correct"]:
                    continue
                matches = [r for r in rows if r.startswith(f"| {case['id']} |")]
                self.assertEqual(len(matches), 1)
                row = matches[0]
                for key in ("expected", "skill", "label", "decision", "selected", "implementation", "reason"):
                    self.assertIn(case[key], row)
                self.assertEqual(regression in row, case["id"] in diff["regressions"])
        ids = ("B068-zh", "B082-en", "A021-en", "A111-zh", "A108-zh")
        for key, label in zip(ids, labels, strict=True):
            self.assertIn(label, next(r for r in rows if key in r))
        self.assertEqual(sum(labels[0] in r for r in rows), 6)
        self.assertIn("A102-en", rendered)
        self.assertIn("A110-en", rendered)
