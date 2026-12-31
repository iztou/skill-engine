"""Counterfactual restrictions for published cohorts or a completed paired evaluation.

Only transient policy and availability overlays, no selections or events.
Score every recommendation, including summary choices and resident guides.
Allow an independent sibling only if both its name and implementation match.
"""
import argparse
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def scenarios(row):
    if row["group"] == "none":
        return
    goals = row.get("targets") or [row]
    targets = tuple((g["skill"], g.get("label", "")) for g in goals)
    families = {name for name, _ in targets}
    yield ("single" if len(targets) == 1 else "all"), targets, ()
    if len(families) > 1:
        for target in targets:
            yield "sibling", (target,), tuple(t for t in targets if t != target)
    for target in targets:
        if target[1]:
            yield "stale", (target,), tuple(t for t in targets if t != target)


def observe(router, row, overlay, variants, *, details=False):
    from skill_engine import cooperation, semantic
    kind, blocked, expected = overlay
    with ExitStack() as stack, semantic.vector_scope():
        if kind == "stale":
            stack.enter_context(patch.dict(variants[blocked[0]], unavailable="source_changed"))
        else:
            stack.enter_context(patch.dict(router.state.rules, {n: "disabled" for n, _ in blocked}))
        batch, omitted = cooperation._batch(router, row["query"], None, (), True, "summary")
    statuses = [status for _, (status, _, _) in batch]
    offered = [(o.skill.name, o.label) for _, (_, _, options) in batch for o in options]
    extra = Counter(offered) - Counter(expected)
    missing = Counter(expected) - Counter(offered)
    wrong = omitted or "ambiguous" in statuses or statuses.count("blocked") != len(blocked)
    result = dict(correct=int(not (extra or missing or wrong)), unexpected_offer=int(bool(extra)),
                  missing_sibling=int(bool(missing)), missing_block=int(statuses.count("blocked") < len(blocked)))
    if details:
        # An incorrect alternative is distinct from an actual offer of the
        # restricted family (or exact implementation for a stale instance).
        restricted = set(blocked) if kind == "stale" else {name for name, _ in blocked}
        denied = {pair for pair in extra if (pair if kind == "stale" else pair[0]) in restricted}
        result.update(restricted_offer=int(bool(denied)), other_offer=int(bool(set(extra) - denied)))
    return result


def versions(scored, root=ROOT, *, version=12):
    if not scored:
        return range(6, version)
    # Never touch the questions before the first paired offline score exists.
    suite = f"acceptance-v{version}"
    folder = root / f"reports/v{version}"
    pin = (root / "tests/quality" / (suite + ".sha256")).read_text().strip()
    claim = json.loads((root / "tests/quality" / (suite + ".first.json")).read_bytes())
    first = json.loads((folder / "acceptance-first.json").read_bytes())
    if (claim["file_sha256"] != pin or first["file_sha256"][suite] != pin or
            any(first[k]["suites"][suite]["total"] != 300 for k in ("baseline", "candidate"))):
        raise ValueError("missing or mismatched paired first results")
    return (version,)


def check(args):
    scored = args.scored_version is not None
    cohorts = versions(scored, version=args.scored_version or args.through + 1)
    from skill_engine.service import Service
    from skill_engine.workspace import WorkspaceView
    service = Service(args.home, "codex", workspace=WorkspaceView(args.workspace),
                      source="desktop", model=args.model)
    service.project = ROOT
    router = service.router()
    variants = {(item[0].name, item[0].variant["label"]): item[3]
                for group in router.catalog.dynamic.values() for item in group}
    if (len(variants) != sum(map(len, router.catalog.dynamic.values()))
            or any(v.get("unavailable") for v in variants.values())):
        raise ValueError("expected a fully available test catalog")
    counts, failures, sources = {}, {}, {}
    for n in cohorts:
        path = ROOT / "tests" / "quality" / f"acceptance-v{n}.json"
        sources[path.name] = sha256(path.read_bytes()).hexdigest()
        if sources[path.name] != path.with_suffix(".sha256").read_text().strip():
            raise ValueError("public data drift")
        for row in json.loads(path.read_bytes()):
            for i, trial in enumerate(scenarios(row)):
                result = observe(router, row, trial, variants, details=scored)
                kind = trial[0]
                tally = counts.setdefault(kind, Counter())
                tally.update(result)
                tally["total"] += 1
                if not result["correct"]:
                    failures.setdefault(kind, {})[row["id"] + "/" + str(i)] = result
    return dict(development=True, profile="next", retrieval="hybrid", sources=sources,
                counts=counts, failures=failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=ROOT)
    parser.add_argument("--workspace", type=Path, default=ROOT / ".console")
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--model", type=Path, default=ROOT / ".models/mini")
    modes = parser.add_mutually_exclusive_group()
    for version in (12, 13, 14):
        modes.add_argument(f"--scored-v{version}", dest="scored_version", action="store_const",
                           const=version, help=f"supplemental contrasts for scored v{version} only")
    for version in (12, 13):
        modes.add_argument(f"--through-v{version}", dest="through", action="store_const", default=11,
                           const=version, help=f"include published cases up to v{version} in development checks")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.checkout.resolve()))
    from skill_engine.retrieval import routing_profile
    with TemporaryDirectory() as home, routing_profile("next"):
        with patch.dict(os.environ, HOME=home, CODEX_HOME=str(Path(home) / ".codex")):
            report = check(args)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    for name, counts in report["counts"].items():
        print(name, dict(counts))


if __name__ == "__main__":
    main()
