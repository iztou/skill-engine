"""Development-only task boundary contrasts. Run with python -IB.

Each non-native prompt gets a second trial with its first target disabled in
memory. Require an explicit block and the exact remaining deliveries. Inspect
summary offers (including ambiguous menus) without issuing grants or events.
"""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests/quality/dependencies.tsv"
SIZES = dict(dependent=24, independent=24, native=24, mixed=16)
COUNT = dict(dependent=1, independent=2, native=0, mixed=1)
IDENTIFIER = re.compile(r"[a-z][a-z0-9-]{0,99}")


def entries():
    with CASES.open(encoding="utf-8") as stream:
        for group, number, expected, text in csv.reader((s for s in stream if not s.startswith("#")),
                                                        delimiter="\t"):
            names = [] if expected == "-" else expected.split("+")
            if (not text.strip() or not re.fullmatch(r"[0-9]{2}", number)
                    or len(names) != COUNT[group] or len(set(names)) != len(names)
                    or not all(IDENTIFIER.fullmatch(name) for name in names)):
                raise ValueError("invalid development row")
            yield group + "-" + number, group, names, text


def observe(router, text):
    from skill_engine import cooperation

    batch, omitted = cooperation._batch(router, text, None, (), True, "summary")
    groups = []
    for index, (_, (kind, reason, options)) in enumerate(batch, 1):
        # Expose ties to the check but never mint choice references. Summary
        # rendering uses catalog metadata only, and does not load a guide.
        group, _, grants = cooperation._prepare(
            f"t{index}", kind, reason, options, prompt="", budget=cooperation.INITIAL_BYTES,
            reader=cooperation.READER, service=None, can_choose=False, mode="summary")
        if (kind not in {"select", "resident", "ambiguous", "none", "blocked"}
                or grants or group["decision"] != kind or group["bytes"] != group["summary_bytes"]):
            raise ValueError("invalid summary trial")
        names = [item["skill"] for item in group["candidates"]]
        if names != [o.skill.name for o in options]:
            raise ValueError("candidate changed during rendering")
        names = [name if IDENTIFIER.fullmatch(name) else "other" for name in names]
        if kind != "none" or names or group["bytes"]:
            groups.append(dict(kind=kind, names=names, summary_bytes=group["summary_bytes"]))
        if reason == "source_changed":
            raise ValueError("catalog changed during trial")
    return groups, omitted


def score(groups, omitted, expected, modes, protected):
    # Native clauses can yield empty 'none' decisions. Every actual offer,
    # including any alternative beside a block, must still be accounted for.
    wanted = expected[1:] if protected else expected
    desired = [("blocked", [], False)] if protected else []
    desired += [(modes[name], [name], modes[name] == "select") for name in wanted]
    actual = [(g["kind"], g["names"], bool(g["summary_bytes"])) for g in groups]
    if actual == desired and not omitted:
        return {"correct"}

    issues = set()
    left = set(wanted)
    for kind, names, summary in actual:
        if (len(names) == 1 and names[0] in left and modes[names[0]] == kind
                and summary == (kind == "select")):
            left.remove(names[0])
        elif names or summary or kind in ("select", "resident", "ambiguous"):
            issues.add("unexpected_offer")
            if kind == "resident":
                issues.add("unexpected_resident")
            if summary:
                issues.add("unexpected_summary")
    if protected and ("blocked", [], False) not in actual:
        issues.add("missing_block")
    if left:
        issues.add("missing_sibling" if protected else "missing_target")
    if omitted:
        issues.add("omitted")
    return issues or {"wrong_structure"}


def check(args):
    from contextlib import nullcontext
    checkout = args.checkout.resolve(strict=True)
    sys.path.insert(0, str(checkout))
    import skill_engine
    from skill_engine.retrieval import norm, routing_profile
    from skill_engine import semantic
    from skill_engine.service import Service
    from skill_engine.workspace import WorkspaceView

    if Path(skill_engine.__file__).resolve().parent != checkout / "skill_engine":
        raise ValueError("incorrect checkout")
    rows = list(entries())
    if (Counter(group for _, group, *_ in rows) != SIZES or len({r[0] for r in rows}) != len(rows)
            or len({r[3] for r in rows}) != len(rows)):
        raise ValueError("incomplete or duplicate development set")
    targets = {key: names for key, _, names, _ in rows}
    for i in range(1, SIZES["dependent"] + 1):
        if targets[f"dependent-{i:02}"] != targets[f"independent-{i:02}"][:1]:
            raise ValueError("mismatched contrast pair")
    trials = {"available": {}, "protected": {}}
    totals = {scenario: Counter() for scenario in trials}
    with routing_profile("next"):
        service = Service(args.home, "codex", workspace=WorkspaceView(args.workspace),
                          model=None if args.lexical else args.model, source="desktop")
        service.project = ROOT
        router = service.router()
        if router is None:
            raise ValueError("test identity paused")
        allowed = {s.name: s for s in router.catalog.skills if router.state(s).allowed}
        modes = {name: "resident" if router.state(s).mode == "resident" else "select"
                 for name, s in allowed.items()}
        for key, group, expected, text in rows:
            if set(expected) - modes.keys():
                raise ValueError("missing test capability")
            with getattr(semantic, "vector_scope", nullcontext)():
                for scenario, buckets in trials.items():
                    protected = scenario == "protected"
                    if protected and not expected:
                        continue
                    overlay = {norm(expected[0]): "disabled"} if protected else {}
                    with patch.dict(router.state.rules, overlay):
                        if protected and router.state(allowed[expected[0]]).allowed:
                            raise ValueError("ineffective disabled policy")
                        groups, omitted = observe(router, text)
                    result = score(groups, omitted, expected, modes, protected)
                    bucket = buckets.setdefault(group, dict(counts=Counter(), failures={}))
                    for tally in (bucket["counts"], totals[scenario]):
                        tally.update(["total", *sorted(result)])
                    if "correct" not in result:
                        detail = dict(issues=sorted(result))
                        if args.diagnostics:
                            detail.update(actual=groups, omitted=omitted)
                        bucket["failures"][key] = detail
    return dict(development=True, profile="next", retrieval="lexical" if args.lexical else "hybrid",
                corpus_sha256=sha256(CASES.read_bytes()).hexdigest(), prompts=len(rows), totals=totals, **trials)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=ROOT)
    parser.add_argument("--workspace", type=Path, default=ROOT / ".console")
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--model", type=Path, default=ROOT / ".models/mini")
    parser.add_argument("--lexical", action="store_true")
    parser.add_argument("--diagnostics", action="store_true", help="include observed metadata for failed IDs")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists() or args.out.is_symlink():
        parser.error("choose a new report file")
    with TemporaryDirectory() as home:
        with patch.dict(os.environ, HOME=home, CODEX_HOME=str(Path(home) / ".codex")):
            report = check(args)
    with args.out.open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2)
        out.write("\n")
    for scenario in ("available", "protected"):
        for group, result in report[scenario].items():
            print(scenario, group, dict(result["counts"]))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        raise SystemExit(f"dependency check failed ({type(error).__name__})") from None
