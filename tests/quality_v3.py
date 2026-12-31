"""Pair two next checkouts on the sealed v3 batch or the public v2 regression."""

import argparse
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys


HERE = Path(__file__).resolve().parent
ROOT, DATA = HERE.parent, HERE / "quality"
V2, V3 = "acceptance-v2", "acceptance-v3"
SPEC = importlib.util.spec_from_file_location("quality_eval", HERE / "quality_eval.py")
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


def batch(suite):
    """Resolve the pin independently in the parent and each worker, before engine imports."""
    if suite == V2:
        digest = gate.v2().pin(DATA)
    elif suite == V3:
        text = (DATA / f"{V3}.sha256").read_text(encoding="ascii")
        match = re.fullmatch(r"([a-f0-9]{64})(?: [ *]acceptance-v3\.json)?\n?", text)
        if not match:
            raise ValueError("invalid digest")
        digest = match[1]
        if (DATA / f"{V2}.sha256").exists() and digest == gate.v2().pin(DATA):
            raise ValueError("reused digest")
    else:
        raise ValueError("unknown suite")
    rows = gate.frozen(DATA / f"{suite}.json", digest)
    gate.v2().validate(rows)
    return digest, rows


def run_worker(checkout, options):
    """Only substitute the data loader. All routing, scripts, scoring and gates are frozen."""
    suite = options["suite"]
    digest, rows = batch(suite)
    if digest != options["file_sha256"]:
        raise ValueError("frozen file changed")

    def load(name, acceptance):
        if name != V2 or acceptance is not None:
            raise ValueError("unexpected batch request")
        return rows

    # A fresh isolated interpreter runs exactly one checkout. run_worker also checks
    # batch_sha256 before the first route, and the input snapshot again after the last.
    gate.cases = load
    result = gate.run_worker(checkout, dict(options, suites=[V2]))
    result["suites"] = {suite: result["suites"][V2]}
    return result


def worker(checkout, options, profile):
    proc = subprocess.run(
        [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "_worker", str(checkout)],
        cwd=ROOT,
        input=json.dumps(options),
        capture_output=True,
        text=True,
        timeout=600,
        env=gate.worker_environment(profile),
    )
    if proc.returncode:
        # Raw worker output and exceptions may contain a prompt, a path or a reference.
        raise RuntimeError("isolated worker failed")
    return dict(json.loads(proc.stdout), profile=profile)


def exposures(case):
    """Classify only observable events. One case can expose several items and channels."""
    def kind(skill, label):
        if case["group"] == "none":
            return "negative"
        if not skill:
            return "unattributed"
        if skill != case["skill"]:
            return "substitute"
        if case["group"] == "stale":
            if not label:
                return "unattributed"
            if label != case["stale_label"]:
                return "substitute"
        return "restricted"

    if case["active"]:
        # The route audit retains the decision but no document. Do not infer bytes.
        channel = {"resident": "resident", "select": "first_select"}.get(case["decision"], "other")
        yield kind(case["selected"], case["implementation"]), channel
    if case["load_allowed"]:
        # The direct probe is by name. A successful stale probe cannot identify the variant.
        yield kind(case["skill"], ""), "direct_load"
    probe = case["replay"]
    if probe["delivered"] and not any(g["candidates"] for g in probe["groups"]):
        yield kind("", ""), "other"
    for group in probe["groups"]:
        for item in group["candidates"]:
            target = kind(item["skill"], item["label"])
            if group["decision"] == "ambiguous" and probe["summary"]:
                yield target, "summary"
            elif group["decision"] == "select" and group.get("index_only"):
                yield target, "index_only"
            elif "chosen" not in group:
                yield target, "other"
        if "chosen" in group:
            item = group["chosen"]
            target = kind(item["skill"], item["label"])
            if item["mode"] == "resident":
                yield target, "resident"
            elif group.get("parts"):
                yield target, "replay_body"


def diagnostics(report):
    """Index failures by case. These counts never enter the frozen judge."""
    failures = {key: [] for key in (
        "first_turn", "single", "multi", "first_single", "first_multi", "false_trigger",
        "negative_delivery", "policy", "invalid_protocol", "all",
    )}
    deliveries = {
        kind: {channel: [] for channel in (
            "all", "first_select", "resident", "summary", "replay_body", "index_only",
            "direct_load", "other",
        )}
        for kind in ("negative", "restricted", "substitute", "unattributed")
    }
    scripts = (("scripted_with_labels", "", "outcome"), ("independent_first_per_group", "first", "first_outcome"))
    multi = {name: {} for name, _, _ in scripts}
    for case in report["cases"]:
        key, group, probe = case["id"], case["group"], case["replay"]
        missed = []
        if not case["correct"]:
            missed.append("first_turn")
        if probe["invalid"] or probe.get("first", {}).get("invalid"):
            missed.append("invalid_protocol")
        if group in ("single", "multi"):
            for name, prefix, outcome in scripts:
                result = case[outcome]
                if not result["complete"]:
                    missed.append(("first_" if prefix else "") + group)
                if group == "multi":
                    count = len((probe[prefix] if prefix else probe)["groups"])
                    bucket = multi[name].setdefault(str(count), dict(total=0, complete=0, failure_ids=[]))
                    bucket["total"] += 1
                    bucket["complete"] += int(result["complete"])
                    if not result["complete"]:
                        bucket["failure_ids"].append(key)
        else:
            if group == "none" and case["active"]:
                missed.append("false_trigger")
            if case["active"] or case["load_allowed"] or probe["delivered"]:
                missed.append("negative_delivery" if group == "none" else "policy")
                events = set(exposures(case))
                for kind, channel in events | {(kind, "all") for kind, _ in events}:
                    deliveries[kind][channel].append(key)
        if missed:
            failures["all"].append(key)
            for tag in missed:
                failures[tag].append(key)
    return dict(failure_ids=failures, delivery_ids=deliveries, multi_by_groups=multi)


def compare(args, options):
    suite = args.suite
    roles = {}
    for role in ("baseline", "candidate"):
        checkout = getattr(args, role).resolve()
        roles[role] = worker(checkout, options, getattr(args, role + "_profile"))
    if roles["baseline"]["input_sha256"] != roles["candidate"]["input_sha256"]:
        raise ValueError("different inventories or policies")
    reports = {role: data["suites"][suite] for role, data in roles.items()}
    return dict(
        agent=args.agent,
        retrieval="lexical" if args.lexical else "hybrid",
        corpus_sha256={suite: options["batch_sha256"]},
        file_sha256={suite: options["file_sha256"]},
        **roles,
        comparison={suite: gate.compare(reports["baseline"], reports["candidate"])},
        diagnostics={role: diagnostics(report) for role, report in reports.items()},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=(V3, V2), default=V3)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, default=ROOT)
    for role in ("baseline", "candidate"):
        parser.add_argument(f"--{role}-profile", choices=("next",), default="next")
    parser.add_argument("--agent", default="codex")
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--workspace", type=Path, default=ROOT / ".console")
    parser.add_argument("--model", type=Path, default=ROOT / ".models/mini")
    parser.add_argument("--lexical", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="exit 1 on candidate gate failure")
    args = parser.parse_args()
    claim = DATA / f"{V3}.first.json"
    if args.out.exists() or args.out.is_symlink() or not args.out.parent.is_dir():
        parser.error("--out must be a new file in an existing directory")
    if args.suite == V3 and (claim.exists() or args.out.resolve() == claim):
        parser.error("acceptance-v3 first run already reserved")
    if not all((root / "skill_engine/service.py").is_file() for root in (args.baseline, args.candidate)):
        parser.error("both source checkouts are required")
    try:
        digest, rows = batch(args.suite)
    except (ValueError, OSError, TypeError, KeyError):
        parser.error("missing or invalid frozen digest, batch or distribution")
    options = dict(
        agent=args.agent, home=str(args.home.resolve()), workspace=str(args.workspace.resolve()),
        model=None if args.lexical else str(args.model.resolve()), suite=args.suite,
        file_sha256=digest, batch_sha256=gate.fingerprint(rows),
    )
    if args.suite == V3:
        # Claim before dispatching either worker. A failure must not unlock a second attempt.
        try:
            with claim.open("x", encoding="utf-8") as stream:
                json.dump(dict(file_sha256=digest, corpus_sha256=options["batch_sha256"]), stream)
                stream.write("\n")
        except OSError:
            parser.error("cannot reserve acceptance-v3 first run")
    try:
        with args.out.open("x", encoding="utf-8") as stream:
            pair = compare(args, options)
            json.dump(pair, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
        parser.error("paired evaluation failed, check worker inputs and inventory consistency")
    for role in ("baseline", "candidate"):
        result = pair[role]["suites"][args.suite]
        print(
            args.suite, role, f"{result['correct']}/{result['total']}",
            "multi", result["multi"]["complete"], "first choice", result["multi"]["first_complete"],
            "unnecessary deliveries", result["negative"]["deliveries"],
            "policy violations", result["policy_violations"],
            "gate", "PASS" if result["release_passed"] else "FAIL",
        )
    return int(args.check and not pair["candidate"]["suites"][args.suite]["release_passed"])


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "_worker":
        print(json.dumps(run_worker(Path(sys.argv[2]), json.load(sys.stdin)), ensure_ascii=False))
    else:
        raise SystemExit(main())
