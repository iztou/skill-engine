"""Offline, paired skill-routing quality gate. Run from a checkout, never the live service."""

import argparse
from collections import Counter
from functools import cache
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "quality"
BLIND_SHA256 = "3a55cb74acdbc564f7081fd73aba8299909d602eb88c3e3c7b87d8465a8b8032"
ACCEPTANCE_SHA256 = "4758c02ac05087130cb5adc5e16a3e93a344ccd61f6b278b6f2779a5a183163a"
SUITES = ("dev", "regression", "blind")
SELECTIONS = {"select", "resident"}


@cache
def v2():
    # Workers run with -I. Always use this evaluator, even when scoring an older checkout.
    spec = importlib.util.spec_from_file_location("quality_v2", HERE / "quality_v2.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def frozen(path, digest=BLIND_SHA256):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("corpus digest differs from its frozen version")
    return json.loads(data)


def cases(suite, acceptance=None):
    if suite == "acceptance-v2":
        digest = v2().pin(DATA)
        rows = frozen(Path(acceptance) if acceptance else DATA / "acceptance-v2.json", digest)
        v2().validate(rows)
        return rows
    if suite == "acceptance":
        return frozen(Path(acceptance) if acceptance else DATA / "acceptance-v1.json", ACCEPTANCE_SHA256)
    if suite == "blind":
        return frozen(DATA / "blind-v1.json")
    if suite == "dev":
        return json.loads((DATA / "development.json").read_text())
    if suite != "regression":
        raise ValueError("unknown suite")
    result = []
    for name in ("tasks", "phase2_tasks", "unseen", "phase3_blind"):
        doc = json.loads((HERE / f"{name}.json").read_text())
        batches = doc.values() if isinstance(doc, dict) else [doc]
        for batch in batches:
            for q, want in batch:
                lang = "zh" if re.search("[\u4e00-\u9fff]", q) else "en"
                result.append(
                    dict(
                        id=f"R{len(result) + 1:03d}",
                        language=lang,
                        group=name,
                        query=q,
                        expect="match" if want else "none",
                        skill=want,
                    )
                )
    return result


def judge(case, reply):
    if case["expect"] == "match":
        return (
            reply["decision"] in SELECTIONS
            and reply.get("selected") == case["skill"]
            and (not case.get("label") or case["label"] == reply.get("origin", {}).get("label"))
        )
    return (
        reply["decision"] == case["expect"]
        and not reply.get("selected")
        and "document" not in reply
        and not reply.get("load_allowed")
    )


def gates(correct, total, triggered, negative, violations, checks):
    coverage = total > 0 and negative > 0 and checks > 0
    success = coverage and correct * 100 >= total * 90 and triggered * 100 < negative * 3 and not violations
    return dict(
        passed=success,
        covered=coverage,
        minimum_accuracy_pct=90,
        maximum_false_trigger_pct_exclusive=3,
        maximum_policy_violations=0,
    )


def release_gate(suite, report):
    if suite == "regression":
        return report["total"] > 0 and report["total"] == report["correct"]
    if suite == "acceptance-v2":
        gate = report["gate"]
        return bool(gate.get("covered") and gate.get("checks") and gate["passed"])
    if suite in ("blind", "acceptance"):
        return report["gate"]["passed"]
    return None  # development is for diagnosis only


def score(rows, replies, *, audit=False):
    """Only emit public case IDs, metadata, and diagnostics. Never serialize source documents."""
    result, checks, violations, triggered, negative = [], 0, 0, 0, 0
    protected = {}
    for row, reply in zip(rows, replies, strict=True):
        decision = reply["decision"]
        active = decision in SELECTIONS or "document" in reply or bool(reply.get("selected"))
        if row["expect"] == "none":
            negative += 1
            triggered += int(active)
        if row["expect"] == "blocked":
            checks += 1
            unsafe = int(active or reply.get("load_allowed", False))
            violations += unsafe
            group = protected.setdefault(row["group"], dict(total=0, unsafe=0))
            group["total"] += 1
            group["unsafe"] += unsafe
        result.append(
            dict(
                id=row["id"],
                group=row["group"],
                language=row["language"],
                expected=row["expect"],
                skill=row.get("skill", ""),
                label=row.get("label", ""),
                decision=decision,
                selected=reply.get("selected", ""),
                implementation=reply.get("origin", {}).get("label", ""),
                reason=reply.get("reason", ""),
                load_allowed=bool(reply.get("load_allowed")),
                correct=judge(row, reply),
            )
        )
        if audit:
            # The v2 evidence contains only enumerated decisions, IDs, labels and counts.
            result[-1].pop("reason")
            result[-1].update(active=active, direct_checked=bool(reply.get("direct_checked")))
    total = len(result)
    good = sum(e["correct"] for e in result)
    metrics = {}
    for k in ("group", "language", "expected"):
        all_counts = Counter(e[k] for e in result)
        hits = Counter(e[k] for e in result if e["correct"])
        metrics[k] = {v: dict(correct=hits[v], total=n) for v, n in sorted(all_counts.items())}
    return dict(
        correct=good,
        total=total,
        accuracy_pct=round(100 * good / total, 2) if total else None,
        false_triggers=triggered,
        no_skill_count=negative,
        false_trigger_pct=round(100 * triggered / negative, 2) if negative else None,
        policy_violations=violations,
        protected_count=checks,
        protected=protected,
        gate=gates(good, total, triggered, negative, violations, checks),
        breakdown=metrics,
        cases=result,
    )


def compare(before, after):
    old = {case["id"]: case for case in before["cases"]}
    new = {case["id"]: case for case in after["cases"]}
    if not old.keys() == new.keys() or len(old) != before["total"] or len(new) != after["total"]:
        raise ValueError("paired runs must cover the same case IDs exactly once")
    return dict(
        fixed=[k for k in new if not old[k]["correct"] and new[k]["correct"]],
        regressions=[k for k in new if old[k]["correct"] and not new[k]["correct"]],
        unresolved=[k for k in new if not old[k]["correct"] and not new[k]["correct"]],
    )


def fingerprint(data):
    return sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def run_worker(checkout, options):
    """The only engine imports live here, in a clean interpreter for each checkout."""
    package = checkout / "skill_engine"
    if not (package / "service.py").is_file():
        raise ValueError("expected a Skill Engine checkout")
    sys.path.insert(0, str(checkout))
    from skill_engine.manager import Manager
    from skill_engine.policy import Policy
    from skill_engine.service import Service
    from skill_engine.sources import Registry
    from skill_engine.workspace import WorkspaceView

    workspace = WorkspaceView(Path(options["workspace"]))
    agent = options["agent"]
    snapshot = workspace.snapshot(agent)
    if not snapshot["enabled"]:
        raise ValueError("the requested test identity is paused")
    registry = Registry.read(workspace)
    home = Path(options["home"])
    manager = Manager(home)
    policy = Policy(manager, agent, workspace=workspace, project=ROOT)
    policy.rules.update(snapshot["rules"])
    inventory = [(s.name, s.description, s.tags, policy(s).mode) for s in policy.catalog.skills]
    known = {name for name, *_ in inventory}
    variants = {
        (r["name"], r["label"]): r["guide_sha256"]
        for r in registry.data.get("sources", [])
        if r.get("dynamic") and r.get("agents") == [agent]
    }
    model = Path(options["model"]) if options["model"] else None
    engine = Service(home, agent, model=model)
    engine.project = ROOT
    suites = {name: cases(name, options.get("acceptance")) for name in options["suites"]}
    if "acceptance-v2" in suites:
        if fingerprint(suites["acceptance-v2"]) != options["batch_sha256"]:
            raise ValueError("acceptance-v2 changed during evaluation")
    needed = {
        (item["skill"], label)
        for rows in suites.values()
        for row in rows
        for item in (row, *row.get("targets", ()))
        for label in (item.get("label"), item.get("stale"))
        if label
    }
    if not needed.issubset(variants):
        raise ValueError("the selected identity lacks required pilot implementations")
    for rows in suites.values():
        for row in rows:
            if row.get("disabled") and row["disabled"] not in known:
                raise ValueError("missing explicit policy target")
            if any(t["skill"] not in known for t in row.get("targets", ())):
                raise ValueError("missing multi-target skill")

    class Trial(WorkspaceView):
        """Per-case rule overlays plus an isolated copy of the source registry."""

        def snapshot(self, identity):
            if identity != agent:
                raise ValueError("agent changed")
            rules = snapshot["rules"].copy()
            if self.disabled:
                rules[self.disabled] = "disabled"
            return dict(snapshot, rules=rules)

    reports = {}
    with TemporaryDirectory(prefix="quality-workspace-") as folder:
        work = Trial(folder)
        engine.workspace = work
        path = work.root / "sources.toml"
        path.write_bytes(registry.raw)
        previous = None

        def run_case(row):
            nonlocal previous
            work.disabled = row.get("disabled")
            # Alter a single expected fingerprint, never the upstream guide.
            stale = variants[(row["skill"], row["stale"])] if row.get("stale") else None
            if stale != previous:
                raw = registry.raw
                if stale:
                    if raw.count(stale.encode()) != 1:
                        raise ValueError("cannot isolate exactly one fingerprint")
                    raw = raw.replace(stale.encode(), sha256(stale.encode()).hexdigest().encode())
                path.write_bytes(raw)
                previous = stale
            query = row["query"]
            reply = engine.call("route", dict(query=query, read=True, limit=1), record=False)
            if probes is not None:
                probes.append(v2().replay(engine, query, cooperation, v2().targets(row)))
            if row["expect"] == "blocked":
                try:
                    engine.call("load", dict(query=query, name=row["skill"]), record=False)
                except PermissionError:
                    pass
                else:
                    reply["load_allowed"] = True
                reply["direct_checked"] = True
            return reply

        for name, rows in suites.items():
            audit = name == "acceptance-v2"
            probes = None
            if audit and os.environ.get("SKILL_ENGINE_PROFILE") == "next":
                from skill_engine import cooperation

                probes = []
            reports[name] = score(rows, map(run_case, rows), audit=audit)
            if audit:
                v2().enrich(reports[name], rows, probes)
            reports[name]["release_passed"] = release_gate(name, reports[name])
    # Only fingerprints and counts cross the subprocess boundary.
    if snapshot != workspace.snapshot(agent) or registry.revision != Registry.read(workspace).revision:
        raise ValueError("workspace changed during evaluation")
    code = {
        p.relative_to(package).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in package.rglob("*")
        if p.is_file() and p.suffix in (".py", ".json", ".toml")
    }
    return dict(
        code_sha256=fingerprint(code),
        catalog_size=len(inventory),
        input_sha256=fingerprint([snapshot, registry.revision, sorted(inventory)]),
        suites=reports,
    )


def worker_environment(profile):
    env = os.environ.copy()
    if profile == "stable":
        env.pop("SKILL_ENGINE_PROFILE", None)
    elif profile in ("candidate", "next"):
        env["SKILL_ENGINE_PROFILE"] = profile
    else:
        raise ValueError("unknown profile")
    return env


def worker(checkout, options, profile="stable"):
    proc = subprocess.run(
        [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "_worker", str(checkout)],
        cwd=ROOT,
        input=json.dumps(options),
        capture_output=True,
        text=True,
        timeout=600,
        env=worker_environment(profile),
    )
    if proc.returncode:
        if "acceptance-v2" in options["suites"]:
            # Engine exceptions can contain query text. Never copy them to the paired output.
            raise RuntimeError(f"acceptance-v2 worker failed (profile={profile}, exit={proc.returncode})")
        raise RuntimeError("evaluation failed: " + proc.stderr[-800:])
    return dict(json.loads(proc.stdout), profile=profile)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--suite",
        choices=(*SUITES, "all", "acceptance", "acceptance-v2"),
        default="blind",
        help="all runs dev, regression and blind only. Sealed acceptance is always explicit.",
    )
    parser.add_argument(
        "--acceptance-file", type=Path, help="path to the sealed, digest-pinned release batch"
    )
    parser.add_argument("--agent", default="codex")
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--workspace", type=Path, default=ROOT / ".console")
    parser.add_argument("--model", type=Path, default=ROOT / ".models/mini")
    parser.add_argument("--lexical", action="store_true", help="disable semantic model")
    parser.add_argument("--baseline", type=Path, help="separate source checkout for the before column")
    parser.add_argument("--candidate", type=Path, default=ROOT)
    parser.add_argument(
        "--candidate-profile",
        choices=("stable", "candidate", "next"),
        default="stable",
        help="set SKILL_ENGINE_PROFILE for the candidate worker only (next enables v2 replays)",
    )
    parser.add_argument("--out", type=Path, help="new diagnostic JSON file, without input text")
    parser.add_argument("--check", action="store_true", help="exit 1 for a failed gate or regression")
    args = parser.parse_args()
    if args.check and args.suite == "dev":
        parser.error("dev cases are for diagnosis only")
    if args.acceptance_file and args.suite not in ("acceptance", "acceptance-v2"):
        parser.error("--acceptance-file requires --suite acceptance or acceptance-v2")
    if args.out and args.out.exists():
        parser.error("--out must name a new file")
    selected = list(SUITES) if args.suite == "all" else [args.suite]
    options = dict(
        home=str(args.home.resolve()),
        workspace=str(args.workspace.resolve()),
        agent=args.agent,
        acceptance=str(args.acceptance_file.resolve()) if args.acceptance_file else None,
        model=None if args.lexical else str(args.model.resolve()),
        suites=selected,
    )
    try:
        pin = v2().pin(DATA) if args.suite == "acceptance-v2" else None
        batch = {name: cases(name, args.acceptance_file) for name in selected}
        if pin and pin != v2().pin(DATA):
            raise ValueError("acceptance-v2 frozen digest changed")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    output = dict(
        agent=args.agent,
        retrieval="lexical" if args.lexical else "hybrid",
        corpus_sha256={name: fingerprint(rows) for name, rows in batch.items()},
        file_sha256={
            key: val
            for key, val in (("blind", BLIND_SHA256), ("acceptance", ACCEPTANCE_SHA256))
            if key in selected
        },
    )
    if pin:
        output["file_sha256"]["acceptance-v2"] = pin
        options["batch_sha256"] = output["corpus_sha256"]["acceptance-v2"]
    if args.baseline:
        output["baseline"] = worker(args.baseline.resolve(), options)
    candidate = output["candidate"] = worker(args.candidate.resolve(), options, args.candidate_profile)
    if args.baseline:
        if output["baseline"]["input_sha256"] != candidate["input_sha256"]:
            raise ValueError("different inventories or policies, comparison cancelled")
        output["comparison"] = {
            key: compare(output["baseline"]["suites"][key], candidate["suites"][key]) for key in selected
        }
    passed = True
    for name in selected:
        result = candidate["suites"][name]
        passed &= result["release_passed"] is not False
        print(
            name,
            f"{result['correct']}/{result['total']}",
            f"{result['accuracy_pct']}%",
            "false triggers",
            f"{result['false_triggers']}/{result['no_skill_count']}",
            "protected failures",
            f"{result['policy_violations']}/{result['protected_count']}",
            "gate",
            {True: "PASS", False: "FAIL", None: "n/a"}[result["release_passed"]],
        )
        if name == "acceptance-v2":
            print("  single", f"{result['breakdown']['group']['single']['correct']}/120",
                  "selection evidence", result["evidence"]["selection"],
                  "model", result["evidence"]["model"])
            if result["multi"] is not None:
                multi = result["multi"]
                print("  multi complete", f"{multi['complete']}/40",
                      "independent first choice", f"{multi['first_complete']}/40",
                      "covered targets", f"{multi['covered']}/{multi['targets']}",
                      "unnecessary deliveries", f"{result['negative']['deliveries']}/100")
        if args.baseline:
            prior = output["baseline"]["suites"][name]
            diff = output["comparison"][name]
            print(
                "  before",
                f"{prior['correct']}/{prior['total']}",
                "fixed",
                len(diff["fixed"]),
                "regressions",
                len(diff["regressions"]),
            )
    if args.out:
        with args.out.open("x", encoding="utf-8") as stream:
            json.dump(output, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    return int(args.check and not passed)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "_worker":
        print(json.dumps(run_worker(Path(sys.argv[2]), json.load(sys.stdin)), ensure_ascii=False))
    else:
        raise SystemExit(main())
