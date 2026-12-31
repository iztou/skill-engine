"""Exercise the paired CLI with synthetic batches only. Never open the actual acceptance set."""

from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
V2, V3 = "acceptance-v2", "acceptance-v3"


def module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


fake = module("test_quality_v2")


class Pair(unittest.TestCase):
    def setUp(self):
        self.assertTrue((HERE / "quality_v3.py").is_file(), "missing paired evaluator")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "tests/quality"
        self.data.mkdir(parents=True)
        for name in ("quality_eval.py", "quality_v2.py", "quality_v3.py"):
            shutil.copyfile(HERE / name, self.data.parent / name)
        package = self.root / "skill_engine"
        package.mkdir()
        for name in ("policy", "sources", "service", "workspace", "manager"):
            (package / f"{name}.py").write_text("from . import *\n")
        (package / "__init__.py").write_text(fake.FAKE_ENGINE)
        (package / "cooperation.py").write_text(fake.FAKE_COOPERATION)
        self.out = self.root / "pair.json"

    def freeze(self, suite=V3, rows=None):
        data = json.dumps(rows if rows is not None else fake.fixture()).encode()
        (self.data / f"{suite}.json").write_bytes(data)
        digest = sha256(data).hexdigest()
        (self.data / f"{suite}.sha256").write_text(f"{digest}  {suite}.json\n")
        return digest

    def invoke(self, *args, errors=0, out=None):
        proc = subprocess.run(
            [sys.executable, "-I", "-B", "tests/quality_v3.py", "--home", ".", "--workspace", ".",
             "--baseline", ".", "--lexical", "--out", str(out or self.out), "--check", *args],
            cwd=self.root, capture_output=True, text=True,
            env=dict(os.environ, SKILL_ENGINE_PROFILE="stable", FAKE_DELIVERIES=str(errors)),
        )
        for secret in (str(self.root), "hidden-query-", "private-"):
            self.assertNotIn(secret, proc.stdout + proc.stderr)
        return proc

    def test_digest_cannot_be_missing_substituted_or_reused(self):
        digest = self.freeze(V2)
        source = self.data / f"{V3}.json"
        source.write_bytes((self.data / f"{V2}.json").read_bytes())
        pin = self.data / f"{V3}.sha256"
        for value in (None, digest, f"{digest}  {V2}.json", "0" * 64, digest + "\n" + digest):
            if value is not None:
                pin.write_text(value)
            with self.subTest(value=value):
                result = self.invoke()
                self.assertEqual(result.returncode, 2)
                self.assertIn("digest", result.stderr)
                self.assertFalse(self.out.exists())

    def test_incomplete_batch_rejected_before_claim(self):
        self.freeze(rows=fake.fixture()[:-1])
        self.assertEqual(self.invoke().returncode, 2)
        self.assertFalse(self.out.exists())
        self.freeze()
        self.assertEqual(self.invoke(errors=2).returncode, 0)

    def test_gate_failure_persists_first_evidence_and_new_output_cannot_rerun_it(self):
        digest = self.freeze()
        result = self.invoke("--candidate", ".", "--candidate-profile", "next", errors=3)
        self.assertEqual(result.returncode, 1, result.stderr)
        raw = self.out.read_text()
        for secret in (str(self.root), "hidden-query-", "private-", "reference", "document"):
            self.assertNotIn(secret, raw)
        pair = json.loads(raw)
        self.assertEqual(pair["file_sha256"], {V3: digest})
        self.assertEqual(pair["corpus_sha256"], {V3: fake.gate.fingerprint(fake.fixture())})
        self.assertEqual(pair["comparison"][V3], dict(fixed=[], regressions=[], unresolved=[]))
        for side in ("baseline", "candidate"):
            self.assertEqual(pair[side]["profile"], "next")
            saved = pair[side]["suites"][V3]
            self.assertEqual(saved["first_turn"]["correct"], 300)
            self.assertEqual(saved["multi"]["complete"], 40)
            self.assertEqual(saved["multi"]["first_complete"], 0)
            self.assertEqual(saved["negative"]["deliveries"], 3)
            self.assertFalse(saved["release_passed"])
            self.assertEqual(saved["gate"]["minimum_complete"], 36)
            self.assertEqual(saved["gate"]["maximum_unnecessary_deliveries"], 2)
            self.assertEqual(saved["evidence"]["model"], "not_measured")
            failures = pair["diagnostics"][side]["failure_ids"]
            self.assertEqual(failures["negative_delivery"], ["none0", "none1", "none2"])
            self.assertEqual(failures["first_multi"], [f"multi{i}" for i in range(40)])
        other = self.root / "another.json"
        self.assertEqual(self.invoke(out=other).returncode, 2)
        self.assertFalse(other.exists())
        self.assertEqual(self.out.read_text(), raw)

    def test_public_regression_preserves_exact_frozen_worker_results_and_refuses_overwrite(self):
        self.freeze(V2)
        args = ("--suite", V2, "--baseline-profile", "next")
        result = self.invoke(*args, errors=2)
        self.assertEqual(result.returncode, 0, result.stderr)
        raw = self.out.read_bytes()
        pair = json.loads(raw)
        self.assertEqual(self.invoke(*args).returncode, 2)
        self.assertEqual(self.out.read_bytes(), raw)
        old = self.root / "old.json"
        result = subprocess.run(
            [sys.executable, "-I", "-B", "tests/quality_eval.py", "--suite", V2,
             "--home", ".", "--workspace", ".", "--lexical", "--out", str(old),
             "--candidate-profile", "next", "--check"],
            cwd=self.root, capture_output=True, text=True, env=dict(os.environ, FAKE_DELIVERIES="2"),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for side in ("baseline", "candidate"):
            self.assertEqual(pair[side], json.loads(old.read_bytes())["candidate"])
        self.assertEqual(self.invoke(*args, out=self.root / "second.json").returncode, 0)

    def test_failed_worker_does_not_copy_traceback_or_allow_second_first_run(self):
        self.freeze()
        (self.root / "skill_engine/cooperation.py").write_text("raise ValueError('private-token')\n")
        self.assertEqual(self.invoke().returncode, 2)
        other = self.root / "again.json"
        self.assertIn("first", self.invoke(out=other).stderr)
        self.assertFalse(other.exists())


class Breakdown(unittest.TestCase):
    def test_exposure_attribution_and_group_counts_are_post_hoc_only(self):
        self.assertTrue((HERE / "quality_v3.py").is_file(), "missing diagnostics")
        replay = fake.Replay()
        replay.v2 = fake.gate.v2()
        a, b = fake.candidate(), fake.candidate("b", "")
        resident = fake.candidate("c", "", resident=True)
        menu = fake.Protocol([fake.group(resident, a)])
        body = fake.Protocol([dict(fake.group(b), summary_bytes=0)])
        result = replay.report(
            changes=dict(disabled0=menu, stale0=body, stale1=fake.Protocol([fake.group(a)]),
                         stale2=fake.Protocol([fake.group(fake.candidate(label="two"))]),
                         none0=body, none1=menu, multi0=fake.Protocol([fake.group(a)]),
                         multi1=fake.Protocol(), single0=menu),
            first=dict(disabled0=dict(decision="resident", selected="c"),
                       disabled1=dict(decision="blocked", load_allowed=True),
                       none0=dict(decision="select", selected="b"), stale3=dict(decision="none")),
        )
        before = json.dumps(result)
        diagnostics = module("quality_v3").diagnostics(result)
        self.assertEqual(json.dumps(result), before)
        exposure = diagnostics["delivery_ids"]
        self.assertEqual(exposure["restricted"]["summary"], ["disabled0"])
        self.assertEqual(exposure["restricted"]["direct_load"], ["disabled1"])
        self.assertEqual(exposure["restricted"]["replay_body"], ["stale2"])
        self.assertEqual(exposure["substitute"]["replay_body"], ["stale0", "stale1"])
        self.assertEqual(exposure["substitute"]["resident"], ["disabled0"])
        self.assertEqual(exposure["negative"]["replay_body"], ["none0"])
        self.assertEqual(exposure["negative"]["summary"], ["none1"])
        self.assertEqual(exposure["negative"]["first_select"], ["none0"])
        failures = diagnostics["failure_ids"]
        self.assertIn("stale3", failures["first_turn"])
        self.assertNotIn("stale3", failures["policy"])
        self.assertEqual(len(failures["policy"]), result["policy_violations"])
        self.assertEqual(failures["multi"], ["multi0", "multi1"])
        self.assertEqual(failures["first_single"], ["single0"])
        self.assertEqual(failures["single"], [])
        split = diagnostics["multi_by_groups"]["scripted_with_labels"]
        self.assertEqual(split["0"]["failure_ids"], ["multi1"])
        self.assertEqual(split["1"]["failure_ids"], ["multi0"])
        self.assertEqual(split["2"]["complete"], 38)


if __name__ == "__main__":
    unittest.main()
