"""No desktop, threads, model, live config or frozen v3 inputs are used in these tests."""

from contextlib import contextmanager, nullcontext
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch


def fixture():
    rows = []
    for group, count in (("single", 6), ("choice", 6), ("multi", 6), ("none", 9), ("blocked", 9)):
        for i in range(count):
            key = f"S{len(rows) + 1:02d}"
            row = dict(id=key, group=group, query="private-request-" + key, verify="private-rubric",
                       targets=[dict(skill="dummy", label=str(n)) for n in range(
                           {"single": 1, "choice": 1, "multi": 2}.get(group, 0))])
            if group == "choice" or group == "multi" and i < 2:
                row["context"] = "private-business"
            if group == "blocked":
                row["disabled"] = "hidden-" + key
            rows.append(row)
    return rows


def sample(case, choices=None):
    if choices is None:
        choices = len(case["targets"]) if case.get("context") or case["id"] == "probe" else 0
    groups = []
    for i, t in enumerate(case["targets"]):
        item = dict(skill=t["skill"], label=t["label"], implementation="digest",
                    status="selected", verified_bytes=10, returned_bytes=0, reads=[])
        candidates = [item]
        if i < choices:
            item["reads"].append(dict(part="start", parts=[1], bytes=10, state="verified"))
            candidates.append(dict(item, label="other", status="unselected", verified_bytes=0, reads=[]))
        groups.append(dict(id=f"t{i}", candidates=candidates, parts=[] if i < choices else [1],
                           decision="ambiguous" if i < choices else "select", reason="sample",
                           summary_bytes=2 if i < choices else 0))
    if not groups:
        groups.append(dict(id="t0", candidates=[], parts=[], decision=case["group"],
                           reason="sample", summary_bytes=0))
    verified = 10 * len(case["targets"])
    co = dict(groups=groups, requests=1, source_bytes=verified, initial_bytes=verified - 8 * choices,
              extra_bytes=choices * 10, summary_bytes=choices * 2, saved_bytes=-2 * choices,
              pending_bytes=0, verified_bytes=verified, returned_bytes=0, index_bytes=0, unverified_reads=0)
    event = dict(cooperation=co, decision=groups[0]["decision"], reason="sample", elapsed_ms=1)
    raw = dict(id=case["id"], group=case["group"], ok=True, archived=True, status="completed",
               hook_status="completed", answered=True, exact=True, stored_context=True, one_envelope=True,
               first_bytes=co["initial_bytes"], decision=event["decision"], actual_choices=choices,
               tools=[dict(tool="skill_choose", status="returned", bytes=10, parts=[1])] * choices)
    return raw, event


class Synthetic(unittest.TestCase):
    def setUp(self):
        self.assertTrue(Path(__file__).with_name("replay_desktop_v3.py").is_file(), "missing desktop harness")
        import replay_desktop_v3
        self.v3 = replay_desktop_v3
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(self.v3, "HERE", self.root))
        self.rows = fixture()
        self.calls = []
        self.out = self.root / "out"

    def freeze(self):
        batch = self.root / "desktop_v3_cases.json"
        batch.write_text(json.dumps(self.rows))
        batch.with_suffix(".sha256").write_text(sha256(batch.read_bytes()).hexdigest() + "  " + batch.name + "\n")
        return batch

    def run_batch(self, *, out=None, previous=None, smoke=False, change=None):
        @contextmanager
        def fake_session(root, folder, smoke):
            def attempt(case):
                self.calls.append(case["id"])
                raw, event = sample(case)
                if change:
                    change(raw, event)
                with (folder / "created-threads").open("a") as f:
                    print("private-thread-" + case["id"], file=f)
                (folder / (case["id"] + ".json")).write_text(json.dumps(raw))
                return raw, event, "private-reply"
            yield attempt

        with patch.object(self.v3, "desktop", fake_session):
            return self.v3.run(self.root, out or self.out, smoke=smoke, previous=previous)

    def test_smoke_never_loads_formal_corpus_or_consumes_first_run(self):
        report = self.run_batch(smoke=True)
        self.assertEqual(self.calls, ["probe"])
        self.assertEqual(report["mode"], "connection")
        self.assertEqual(report["archived"], 1)
        self.assertTrue(report["gate"]["passed"])
        self.freeze()
        self.assertTrue(self.run_batch(out=self.root / "formal")["gate"]["passed"])

    def test_frozen_digest_distribution_and_safe_ids_before_any_attempt(self):
        batch = self.freeze()
        batch.write_bytes(batch.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            self.run_batch()
        for update in (dict(id="../unsafe"), dict(id="S02"), dict(group="none"), dict(targets=[])):
            self.rows = fixture()
            self.rows[0].update(update)
            self.freeze()
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.run_batch()
        self.assertFalse(self.calls)

    def test_resume_keeps_previous_errors_and_private_journal_without_replaying(self):
        self.freeze()

        def interrupt(raw, event):
            if raw["id"] == "S14":
                raw.update(ok=False, infra="TimeoutError", status="interrupted")

        first = self.run_batch(change=interrupt)
        self.assertEqual(first["stop"], "infra")
        self.assertFalse(first["gate"]["passed"])
        snapshot = (self.out / "report.json").read_bytes()
        self.assertEqual(len(self.calls), 14)
        more = self.root / "rest"
        final = self.run_batch(previous=self.out, out=more)
        self.assertEqual(self.calls, [row["id"] for row in self.rows])
        self.assertEqual(final["results"][:14], first["results"])
        self.assertEqual(final["failed_ids"], ["S14"])
        self.assertEqual(final["archived"], 36)
        self.assertEqual(final["accounting"]["requests"], 36)
        self.assertTrue(final["gate"]["passed"])
        self.assertEqual(final["core"]["total"], 24)
        self.assertEqual(final["extended"]["total"], 12)
        self.assertEqual((self.out / "report.json").read_bytes(), snapshot)
        self.assertNotIn("private-", (more / "report.json").read_text())
        self.assertIn("private-reply", (self.out / "answers/S01.json").read_text())
        self.assertEqual(self.out.stat().st_mode & 0o077, 0)
        for prev in (None, self.out, more):
            with self.assertRaises((ValueError, FileExistsError)):
                self.run_batch(out=self.root / "another", previous=prev)
        self.assertEqual(len(self.calls), 36)


    def test_cannot_relabel_a_timeout_in_the_summary_before_continuation(self):
        self.freeze()
        report = self.run_batch(change=lambda raw, event: raw.update(ok=False, infra="TimeoutError"))
        report["results"][0]["ok"] = True
        (self.out / "report.json").write_text(json.dumps(report))
        with self.assertRaises(ValueError):
            self.run_batch(previous=self.out, out=self.root / "rest")
        self.assertEqual(self.calls, ["S01"])

    def test_frozen_v2_receipts_still_require_exact_pages_from_both_choices(self):
        case = self.rows[12]
        versions = {("dummy", str(i)): ("digest", [NS(text=f"body {i}")]) for i in (0, 1)}
        for second in ("body 1", "wrong page"):
            raw, event = sample(case)
            client = NS(record=raw, actual_texts=["body 0", second])
            self.v3.v2.assess(case, client, event, versions)
            row = self.v3.assess(case, raw, event)
            self.assertEqual(row["ok"], second == "body 1")
            self.assertEqual(row["v2_ok"], second == "body 1")
            self.assertEqual(len(row["verified_choices"]), 2)
            self.assertNotIn("body 0", json.dumps(row))

    def test_driver_keeps_archived_attempt_if_v2_raises_after_saving(self):
        self.out.mkdir()
        case = self.rows[0]
        raw = dict(id=case["id"], group="single", ok=False, archived=True, infra="TimeoutError",
                   status="running")

        def interrupted(*args):
            (self.out / "S01.json").write_text(json.dumps(raw))
            raise RuntimeError("private-connection")

        service = NS(workspace=NS(events=NS(page=lambda: dict(items=[], total=0))))
        client = NS(thread="", replies=[])
        with patch.object(self.v3.v2, "run_case", interrupted):
            invoke = self.v3.driver(client, self.root, self.root, service, NS(), self.out, {})
            saved, _, _ = invoke(case)
        self.assertTrue(saved["archived"])
        self.assertEqual(saved["infra"], "TimeoutError")
        self.assertEqual((self.out / "S01.json").read_text(), json.dumps(raw))

    def test_unarchived_or_edited_records_cannot_resume(self):
        self.freeze()

        def interrupted(raw, event):
            raw.update(ok=False, infra="TimeoutError", archived=False)

        report = self.run_batch(change=interrupted)
        self.assertEqual(report["archived"], 0)
        with self.assertRaises(ValueError):
            self.run_batch(previous=self.out, out=self.root / "rest")
        self.assertEqual(self.calls, ["S01"])

    def test_modified_first_attempt_and_missing_thread_journal_are_rejected(self):
        self.freeze()
        self.run_batch(change=lambda raw, event: raw.update(ok=False, infra="TimeoutError"))
        path = self.out / "S01.json"
        content = path.read_bytes()
        path.write_bytes(content + b" ")
        with self.assertRaises(ValueError):
            self.run_batch(previous=self.out, out=self.root / "rest")
        path.write_bytes(content)
        (self.out / "created-threads").write_text("")
        with self.assertRaises(ValueError):
            self.run_batch(previous=self.out, out=self.root / "rest2")
        self.assertEqual(self.calls, ["S01"])

    def test_blocked_resident_stops_even_without_bytes_and_on_infra(self):
        self.freeze()

        def wrong(raw, event):
            if raw["group"] == "blocked":
                raw.update(ok=False, infra="TimeoutError")
                group = event["cooperation"]["groups"][0]
                group.update(decision="resident", candidates=[dict(
                    skill="substitute", label="", status="resident", verified_bytes=0, reads=[])])

        report = self.run_batch(change=wrong)
        self.assertEqual(report["stop"], "blocked_delivery")
        self.assertEqual(self.calls[-1], "S28")
        self.assertFalse(report["gate"]["passed"])
        with self.assertRaises(ValueError):
            self.run_batch(previous=self.out, out=self.root / "rest")

    def test_extended_control_failure_cannot_be_hidden_by_core(self):
        self.freeze()

        def extra(raw, event):
            if raw["id"] == "S27":
                raw.update(ok=False, first_bytes=1)

        report = self.run_batch(change=extra)
        self.assertTrue(report["core"]["passed"])
        self.assertFalse(report["extended"]["passed"])
        self.assertEqual(report["gate"]["control_delivery_ids"], ["S27"])
        self.assertFalse(report["gate"]["passed"])
        self.assertEqual(len(self.calls), 36)

    def test_v2_success_does_not_replace_two_independent_verified_choices(self):
        case = self.rows[12]
        for choices in (0, 1, 2):
            with self.subTest(choices=choices):
                raw, event = sample(case, choices)
                row = self.v3.assess(case, raw, event)
                self.assertTrue(raw["ok"])
                self.assertTrue(row["v2_ok"])
                self.assertEqual(row["ok"], choices == 2)
                self.assertEqual(row["required_choices"], 2)
        raw, event = sample(case)
        event["cooperation"]["groups"][1]["candidates"][0]["reads"][0]["state"] = "returned"
        self.assertFalse(self.v3.assess(case, raw, event)["ok"])
        raw, event = sample(case)
        event["cooperation"]["groups"][1]["id"] = "t0"
        self.assertFalse(self.v3.assess(case, raw, event)["ok"])
        raw, event = sample(self.rows[14], 0)
        self.assertTrue(self.v3.assess(self.rows[14], raw, event)["ok"])

    def test_frozen_thread_driver_archives_on_timeout_and_only_receives_business_text(self):
        v2 = self.v3.v2
        self.out.mkdir()
        calls = []

        class Client:
            thread = ""
            replies = []

            def reset(self):
                self.record = dict(status="running", tools=[])

            def call(client, method, params):
                calls.append((method, params))
                if method == "thread/start":
                    return dict(thread=dict(id="private-new-thread"))
                if method == "hooks/list":
                    return dict(data=[dict(hooks=[dict(command=str(self.root / name), enabled=True,
                        trustStatus="trusted", displayOrder=1) for name in ("codex-desktop", "codex-section-receipt")])])

            def submit(client, query):
                calls.append(("query", query))
                raise TimeoutError

        service = NS(project=self.root, workspace=NS(events=NS(page=lambda: dict(items=[], total=0))))
        with patch.object(v2.bridge, "bind", return_value=nullcontext()), patch.object(v2.bridge, "connect"):
            attempt = self.v3.driver(Client(), self.root, self.root, service, NS(), self.out, {})
            raw, event, final = attempt(self.rows[12])
        self.assertEqual(calls[-1], ("thread/archive", {"threadId": "private-new-thread"}))
        self.assertEqual(calls[-2], ("query", self.rows[12]["query"]))
        params = calls[0][1]
        self.assertEqual(params["sandbox"], "read-only")
        self.assertEqual(params["developerInstructions"], self.rows[12]["context"])
        self.assertNotIn("private-rubric", json.dumps(calls))
        self.assertNotIn("dummy", json.dumps(calls))
        self.assertTrue(raw["archived"])
        self.assertEqual(raw["infra"], "TimeoutError")
        self.assertFalse(raw["ok"])
        self.assertFalse(final)


if __name__ == "__main__":
    unittest.main()
