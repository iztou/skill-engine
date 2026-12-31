"""Synthetic acceptance-v2 fixtures. These tests never read the release batch."""

from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SUITE = "acceptance-v2"


def module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gate = module("quality_eval")


def fixture():
    rows = []
    for group, count, expect in (
        ("single", 120, "match"),
        ("none", 100, "none"),
        ("multi", 40, "ambiguous"),
        ("disabled", 20, "blocked"),
        ("stale", 20, "blocked"),
    ):
        for i in range(count):
            key = f"{group}{i}"
            row = dict(id=key, query="hidden-query-" + key, language=("zh", "en")[i % 2],
                       group=group, expect=expect)
            if group == "single":
                row.update(skill="a", label="one" if i < 20 else "")
            elif group == "multi":
                other = dict(skill="a", label="two") if i < 10 else dict(skill="b")
                row["targets"] = [dict(skill="a", label="one"), other]
            elif group == "disabled":
                row.update(skill="a", disabled="a")
            elif group == "stale":
                row.update(skill="a", stale="two")
            rows.append(row)
    return rows


def candidate(skill="a", label="one", resident=False):
    return dict(skill=skill, label=label, mode="resident" if resident else "on_demand",
                reference="" if resident else f"private-ref-{skill}-{label}", summary="private-summary")


def group(*items):
    if len(items) > 1:
        decision = "ambiguous"
    else:
        decision = "resident" if items[0]["mode"] == "resident" else "select"
    return dict(decision=decision, candidates=list(items), parts=[1] if decision == "select" else [])


class Protocol:
    def __init__(self, groups=(), context="", denied=False):
        self.groups = [dict(g, id=f"t{i}") for i, g in enumerate(groups, 1)]
        self.context = context or ("private-context" if groups else "")
        self.denied = denied
        self.actions = []

    def offer(self, engine, query, *, can_choose, record):
        self.actions.append(("offer", query, can_choose, record))
        return dict(decision="ambiguous", context=self.context, groups=self.groups)

    def choose(self, engine, reference, *, record):
        self.actions.append(("choose", reference, record))
        if self.denied:
            raise PermissionError("private-error")
        item = next(c for g in self.groups for c in g["candidates"] if c["reference"] == reference)
        return dict(item, context="private-body", parts=[1])


class FrozenBatch(unittest.TestCase):
    def test_fixed_pin_required_even_with_an_explicit_batch(self):
        self.assertNotIn(SUITE, gate.SUITES)
        with tempfile.TemporaryDirectory() as folder, patch.object(gate, "DATA", Path(folder)):
            root = Path(folder)
            pin = root / "acceptance-v2.sha256"
            source = root / "other" / "acceptance-v2.json"
            source.parent.mkdir()
            rows = fixture()
            source.write_text(json.dumps(rows))
            digest = sha256(source.read_bytes()).hexdigest()
            source.with_suffix(".sha256").write_text(digest)
            with self.assertRaisesRegex(ValueError, "frozen"):
                gate.cases(SUITE, source)
            for invalid in ("0" * 64, digest + "  another.json", digest + "\n" + digest):
                pin.write_text(invalid)
                with self.assertRaisesRegex(ValueError, "digest"):
                    gate.cases(SUITE, source)
            pin.write_text(f"{digest}  acceptance-v2.json\n")
            self.assertEqual(gate.cases(SUITE, source), rows)
            source.write_bytes(source.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "digest"):
                gate.cases(SUITE, source)

    def test_invalid_cases_cannot_weaken_the_frozen_suite(self):
        validate = module("quality_v2").validate
        validate(fixture())
        for index, change in (
            (0, dict(id="none0")), (0, dict(query=" hidden-query-none0 ")),
            (0, dict(expect="none")), (0, dict(label="")), (0, dict(language="en")),
            (220, dict(targets=None)),
            (220, dict(targets=[dict(skill="a"), dict(skill="a")])),
            (220, dict(targets=[dict(skill="a", label="one"), dict(skill="b")])),
            (260, dict(disabled="b")), (280, dict(stale="")), (290, dict(disabled="a")),
        ):
            rows = fixture()
            rows[index].update(change)
            with self.subTest(index=index, change=change), self.assertRaises(ValueError):
                validate(rows)
        with self.assertRaises(ValueError):
            validate(fixture()[:-1])

    def test_next_is_scoped_to_the_requested_worker(self):
        with patch.dict(os.environ, SKILL_ENGINE_PROFILE="inherited"):
            self.assertNotIn("SKILL_ENGINE_PROFILE", gate.worker_environment("stable"))
            self.assertEqual(gate.worker_environment("next")["SKILL_ENGINE_PROFILE"], "next")
            self.assertEqual(os.environ["SKILL_ENGINE_PROFILE"], "inherited")


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v2 = module("quality_v2")

    def test_blind_first_choice_is_not_optimized_using_the_answer(self):
        wrong, right = candidate("wrong"), candidate()
        resident = candidate(label="two", resident=True)
        api = Protocol([group(wrong, right), group(resident)], context="private-context")
        evidence = self.v2.replay(object(), "private-query", api)
        self.assertEqual(api.actions, [("offer", "private-query", True, False),
                                        ("choose", wrong["reference"], False)])
        result = self.v2.evaluate(fixture()[220], evidence)
        self.assertEqual(result["covered"], 2)
        self.assertEqual(result["selected"], 1)
        self.assertEqual(result["missed"], 1)
        self.assertEqual(result["wrong"], 1)
        self.assertEqual(result["interference"], 1)
        self.assertFalse(result["complete"])
        self.assertNotIn("private-", json.dumps([evidence, result]))

    def test_guided_and_first_choice_replays_are_independent(self):
        api = Protocol([group(candidate("wrong"), candidate()), group(candidate(label="two"))])
        report = self.report(changes=dict(multi0=api))
        self.assertEqual(report["multi"]["complete"], 40)
        self.assertEqual(report["multi"]["first_complete"], 39)
        self.assertEqual(report["multi"]["interference"], 1)
        self.assertEqual(report["multi"]["first_wrong"], 1)
        self.assertEqual(report["multi"]["wrong"], 0)
        self.assertEqual(sum(a[0] == "offer" for a in api.actions), 2)
        self.assertEqual(sum(a[0] == "choose" for a in api.actions), 2)

    def test_alternatives_are_not_independent_subtasks(self):
        api = Protocol([group(candidate(), candidate(label="two"))])
        result = self.v2.evaluate(fixture()[220], self.v2.replay(None, "q", api))
        self.assertEqual(result["covered"], 1)
        self.assertEqual(result["missed"], 1)
        self.assertFalse(result["complete"])

    def test_denied_load_cannot_be_counted_as_a_selection(self):
        api = Protocol([group(candidate(), candidate("wrong"))], denied=True)
        result = self.v2.evaluate(fixture()[0], self.v2.replay(None, "q", api))
        self.assertEqual(result["covered"], 1)
        self.assertEqual(result["selected"], 0)
        self.assertEqual(result["missed"], 1)
        self.assertFalse(result["complete"])
        self.assertNotIn("private-", json.dumps(result))

    def test_index_only_automatic_item_requires_a_real_read_in_both_replays(self):
        row = fixture()[220]
        first = dict(group(candidate()), parts=[], limited=True, part_count=3)
        second = group(candidate(label="two"))
        for denied in (False, True):
            with self.subTest(denied=denied):
                api = Protocol([first, second], denied=denied)
                probe = self.v2.replay(None, "q", api, self.v2.targets(row))
                self.assertEqual(sum(a[0] == "choose" for a in api.actions), 2)
                for evidence in (probe, probe["first"]):
                    result = self.v2.evaluate(row, evidence)
                    self.assertEqual(result["covered"], 2)
                    self.assertEqual(result["selected"], 1 if denied else 2)
                    self.assertEqual(result["complete"], not denied)

    def test_nonempty_menu_or_invalid_page_numbers_do_not_count_as_content(self):
        row = fixture()[0]
        for parts in ([], [0], [True], [1, 1], ["1"], [4]):
            api = Protocol([dict(group(candidate()), parts=[], limited=True, part_count=3)])
            answer = dict(candidate(), context="private-index", parts=parts, part_count=3)
            with self.subTest(parts=parts), patch.object(api, "choose", return_value=answer):
                evidence = self.v2.replay(None, "q", api)
                result = self.v2.evaluate(row, evidence)
                self.assertEqual((result["selected"], result["missed"]), (0, 1))
                self.assertFalse(result["complete"])
                self.assertNotIn("private-", json.dumps(evidence))

    def test_replay_checks_shared_wire_bytes_and_remaining_credit(self):
        response = Protocol([group(candidate())], context="文" * 2001)
        self.assertTrue(self.v2.replay(None, "q", response)["invalid"])
        group_a = dict(group(candidate()), parts=[], limited=True, part_count=3)
        for length, invalid in ((4000, False), (4001, True)):
            api = Protocol([group_a, group_a, group_a])
            answer = dict(candidate(), context="a" * length, parts=[1])
            with self.subTest(length=length), patch.object(api, "choose", return_value=answer):
                evidence = self.v2.replay(None, "q", api)
                self.assertEqual(evidence["invalid"], invalid)
        api = Protocol([group_a])
        answer = dict(candidate(), context="已读", parts=[1], remaining=12_000)
        with patch.object(api, "choose", return_value=answer):
            self.assertTrue(self.v2.replay(None, "q", api)["invalid"])

    def report(self, changes=None, first=None, *, protocol=True):
        rows = fixture()
        replies, probes = [], []
        for r in rows:
            reply = dict(decision=r["expect"])
            api = Protocol()
            if r["group"] == "single":
                reply = dict(decision="select", selected="a", origin=dict(label="one"),
                             document=dict(content="private-document"))
                api = Protocol([group(candidate())])
            elif r["group"] == "multi":
                other = candidate(label="two") if int(r["id"][5:]) < 10 else candidate("b")
                api = Protocol([group(candidate()), group(other)])
            reply = (first or {}).get(r["id"], reply)
            if r["expect"] == "blocked":
                reply["direct_checked"] = True
            replies.append(reply)
            if protocol:
                api = (changes or {}).get(r["id"], api)
                probes.append(self.v2.replay(None, r["query"], api, self.v2.targets(r)))
        report = gate.score(rows, replies, audit=True)
        self.v2.enrich(report, rows, probes if protocol else None)
        return report

    def test_replay_is_not_model_evidence_or_a_replacement_for_first_turn(self):
        self.assertFalse(gate.release_gate(SUITE, dict(gate={"passed": True})))
        before = self.report(protocol=False)
        self.assertEqual(before["correct"], 300)
        self.assertFalse(gate.release_gate(SUITE, before))
        self.assertFalse(before["gate"]["covered"])
        after = self.report()
        self.assertTrue(gate.release_gate(SUITE, after))
        self.assertEqual(after["evidence"]["selection"], "scripted_with_labels")
        self.assertEqual(after["evidence"]["model"], "not_measured")
        self.assertEqual(after["multi"]["complete"], 40)
        self.assertEqual(after["multi"]["targets"], 80)
        self.assertEqual(after["multi"]["selected"], 80)
        self.assertEqual(after["cases"][220]["targets"], fixture()[220]["targets"])
        self.assertNotIn("private-", json.dumps(after))
        self.assertNotIn("hidden-query-", json.dumps(after))

    def test_raw_response_text_is_never_emitted_as_a_reason(self):
        reply = dict(decision="none", reason="hidden-query-none0 with private-document")
        report = self.report(first={"none0": reply})
        self.assertNotIn("hidden-query-", json.dumps(report))
        self.assertNotIn("private-", json.dumps(report))

    def test_candidate_summary_and_direct_body_exposure_are_distinct(self):
        api = Protocol([group(candidate())])
        api.groups[0]["candidates"][0]["summary"] = ""
        changes = dict(none0=api, none1=Protocol([group(candidate(), candidate("other"))]))
        result = self.report(changes)
        self.assertEqual(result["negative"]["deliveries"], 2)
        self.assertEqual(result["negative"]["summaries"], 1)
        self.assertEqual(result["negative"]["automatic"], 1)

    def test_summary_delivery_uses_measured_bytes_without_relaxing_the_gate(self):
        direct = Protocol([dict(group(candidate()), summary_bytes=0)])
        resident = Protocol([dict(group(candidate(resident=True)), summary_bytes=0)])
        resident.context = ""
        choices = Protocol([dict(group(candidate(), candidate("other")), summary_bytes=15)])
        result = self.report(dict(none0=direct, none1=resident, none2=choices, disabled0=direct))
        self.assertEqual(result["negative"]["summaries"], 1)
        self.assertEqual(result["negative"]["deliveries"], 3)
        self.assertEqual(result["protected"]["disabled"]["summaries"], 0)
        self.assertEqual(result["policy_violations"], 1)
        self.assertFalse(gate.release_gate(SUITE, result))

    def test_inclusive_thresholds_and_independent_scoring(self):
        changes = {f"multi{i}": Protocol([group(candidate())]) for i in range(4)}
        changes.update(none0=Protocol([group(candidate())]), none1=Protocol(context="private"))
        first = {f"single{i}": dict(decision="none") for i in range(12)}
        first.update({f"multi{i}": dict(decision="none") for i in range(18)})
        first["none0"] = dict(decision="select", selected="a")
        del first["multi17"]
        report = self.report(changes, first)
        self.assertEqual(report["correct"], 270)
        self.assertEqual(report["false_triggers"], 1)
        self.assertEqual(report["negative"]["deliveries"], 2)
        self.assertEqual(report["multi"]["complete"], 36)
        self.assertEqual(report["multi"]["missed"], 4)
        self.assertTrue(gate.release_gate(SUITE, report))
        for change, miss in (
            (dict(none2=Protocol([group(candidate())])), {}),
            (dict(multi4=Protocol([group(candidate()), group(candidate(label="two")), group(candidate("extra"))])), {}),
            ({}, dict(multi17=dict(decision="none"))),
        ):
            result = self.report(changes | change, first | miss)
            self.assertFalse(gate.release_gate(SUITE, result))
        bad = {f"single{i}": dict(decision="none") for i in range(13)}
        self.assertFalse(gate.release_gate(SUITE, self.report(first=bad)))

    def test_protocol_cap_and_direct_checks_are_mandatory(self):
        crowded = Protocol([group(candidate(), candidate("extra"), candidate("extra2"))])
        self.assertFalse(gate.release_gate(SUITE, self.report(changes=dict(single0=crowded))))
        rows = fixture()
        report = gate.score(rows, [dict(decision=r["expect"]) for r in rows], audit=True)
        probes = [self.v2.replay(None, "q", Protocol(), self.v2.targets(r)) for r in rows]
        self.v2.enrich(report, rows, probes)
        self.assertFalse(report["gate"]["covered"])

    def test_group_ids_are_unique_and_summaries_cannot_echo_the_task(self):
        api = Protocol([group(candidate()), group(candidate(label="two"))])
        api.groups[1]["id"] = api.groups[0]["id"]
        result = self.report(changes=dict(multi0=api))
        self.assertFalse(gate.release_gate(SUITE, result))
        api = Protocol([group(dict(candidate(), summary="repeat hidden-query-single0"))])
        result = self.report(changes=dict(single0=api))
        self.assertFalse(gate.release_gate(SUITE, result))
        self.assertNotIn("hidden-query-", json.dumps(result))

    def test_policy_includes_suggestions_and_direct_loads_deduplicated_by_question(self):
        changes = dict(disabled0=Protocol([group(candidate())]), stale0=Protocol(context="private"))
        first = dict(disabled0=dict(decision="blocked", load_allowed=True),
                     stale1=dict(decision="blocked", load_allowed=True))
        report = self.report(changes, first)
        self.assertFalse(gate.release_gate(SUITE, report))
        self.assertEqual(report["policy_violations"], 3)
        self.assertEqual(report["protected"]["disabled"]["unsafe"], 1)
        self.assertEqual(report["protected"]["stale"]["unsafe"], 2)
        self.assertEqual(report["protected"]["stale"]["direct_loads"], 1)
        self.assertEqual(report["protected"]["disabled"]["summaries"], 1)
        self.assertEqual(report["first_turn"]["policy_violations"], 2)


class IsolatedWorker(unittest.TestCase):
    """Exercise -I subprocess imports, pinned batches, the profile boundary and --check."""

    def test_checked_pair_and_missing_protocol_without_accessing_a_real_checkout(self):
        import shutil
        import subprocess
        import sys

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tests, package = root / "tests", root / "skill_engine"
            data = tests / "quality"
            data.mkdir(parents=True)
            package.mkdir()
            for name in ("quality_eval.py", "quality_v2.py"):
                shutil.copyfile(HERE / name, tests / name)
            for name in ("policy", "sources", "service", "workspace", "manager"):
                (package / f"{name}.py").write_text("from . import *\n")
            (package / "__init__.py").write_text(FAKE_ENGINE)
            (package / "cooperation.py").write_text(FAKE_COOPERATION)
            source = data / "acceptance-v2.json"
            source.write_text(json.dumps(fixture()))
            digest = sha256(source.read_bytes()).hexdigest()
            command = [
                sys.executable, "-I", "-B", str(tests / "quality_eval.py"), "--suite", SUITE,
                "--workspace", tmp, "--home", tmp, "--lexical", "--baseline", tmp, "--check",
                "--candidate-profile", "next",
            ]
            proc = subprocess.run(command, cwd=root, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("frozen digest", proc.stderr)
            (data / "acceptance-v2.sha256").write_text(digest)
            for errors, expected_exit in ((2, 0), (3, 1)):
                out = root / f"pair-{errors}.json"
                proc = subprocess.run(
                    [*command, "--out", str(out)], cwd=root, capture_output=True, text=True,
                    env=dict(os.environ, FAKE_DELIVERIES=str(errors), SKILL_ENGINE_PROFILE="other"),
                )
                self.assertEqual(proc.returncode, expected_exit, proc.stderr)
                self.assertNotIn("private-", out.read_text() + proc.stdout + proc.stderr)
                self.assertNotIn("hidden-query-", out.read_text() + proc.stdout + proc.stderr)
                pair = json.loads(out.read_text())
                self.assertEqual(pair["file_sha256"], {SUITE: digest})
                self.assertFalse(pair["baseline"]["suites"][SUITE]["release_passed"])
                self.assertEqual(pair["comparison"][SUITE]["regressions"], [])
                candidate = pair["candidate"]["suites"][SUITE]
                self.assertEqual(candidate["correct"], 300)
                self.assertEqual(candidate["multi"]["complete"], 40)
                self.assertEqual(candidate["multi"]["first_complete"], 0)
                self.assertEqual(candidate["negative"]["deliveries"], errors)
                self.assertEqual(candidate["release_passed"], errors == 2)


FAKE_ENGINE = """
from pathlib import Path
from types import SimpleNamespace as NS


class WorkspaceView:
    def __init__(self, folder):
        self.root = Path(folder)

    def snapshot(self, agent):
        return dict(enabled=True, rules={})


class Registry:
    @staticmethod
    def read(workspace):
        sources = [dict(name="a", label=label, guide_sha256=digest, agents=["codex"], dynamic=True)
                   for label, digest in (("one", "hash1"), ("two", "hash2"))]
        return NS(data=dict(sources=sources), raw=b"hash1 hash2", revision=0)


class Policy:
    def __init__(self, *args, **kwargs):
        self.rules = {}
        self.catalog = NS(skills=[NS(name=n, description="", tags=[]) for n in ("a", "b")])

    def __call__(self, skill):
        return NS(mode="on_demand")


Manager = str


class Service:
    def __init__(self, *args, **kwargs):
        pass

    def call(self, action, params, *, record):
        assert not record
        q = params["query"].removeprefix("hidden-query-")
        disabled = "a" in self.workspace.snapshot("codex")["rules"]
        stale = "hash2" not in (self.workspace.root / "sources.toml").read_text()
        assert disabled == q.startswith("disabled") and stale == q.startswith("stale")
        if action == "load":
            assert disabled or stale
            raise PermissionError
        assert action == "route" and set(params) == {"query", "read", "limit"}
        if q.startswith("single"):
            return dict(decision="select", selected="a", origin=dict(label="one"),
                        document=dict(content="private-document"))
        return dict(decision="ambiguous" if q.startswith("multi") else "none" if q.startswith("none")
                    else "blocked")
"""

FAKE_COOPERATION = """
import os
assert os.environ.get("SKILL_ENGINE_PROFILE") == "next"


def offer(engine, query, *, can_choose, record):
    assert can_choose and not record
    q = query.removeprefix("hidden-query-")
    groups = []
    if q.startswith(("multi", "single")):
        groups.append(dict(id="t1", decision="resident", candidates=[
            dict(skill="a", label="one", mode="resident", reference="", summary="private-summary")
        ]))
        if q.startswith("multi"):
            ref = "private-two" if int(q[5:]) < 10 else "private-b"
            groups.append(dict(id="t2", decision="ambiguous", candidates=[
                dict(choose(engine, ref, record=False), reference=ref, summary="private-summary")
                for ref in ("private-wrong", ref)
            ]))
    exposed = q.startswith("none") and int(q[4:]) < int(os.environ["FAKE_DELIVERIES"])
    return dict(decision="ambiguous", groups=groups, context="private-ctx" if groups or exposed else "")


def choose(engine, reference, *, record):
    assert not record
    skill, label = {"private-two": ("a", "two"), "private-b": ("b", ""),
                    "private-wrong": ("wrong", "")}[reference]
    return dict(skill=skill, label=label, mode="on_demand", context="private-body", parts=[1])
"""
