"""Compare retrieval signals on public data only; never use this as a release gate."""
import argparse
import json
from pathlib import Path
import sys
from unittest.mock import patch

import quality_eval as gate


def semantic_only(router, query):
    # Replace the ranking function in this offline process only. Identity,
    # policy, literal guards, confidence and implementation matching stay on.
    skills = [s for s in router.catalog.skills if s.name != "skill-discovery"]
    sims = router.semantic.similarities(skills, query)
    hits = [(round(sims[s.id] * 100, 4), s) for s in skills if sims[s.id] >= 0.30]
    return sorted(hits, key=lambda p: (-p[0], p[1].name, p[1].id)), set(), sims


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--workspace", type=Path, default=gate.ROOT / ".console")
    parser.add_argument("--model", type=Path, default=gate.ROOT / ".models/mini")
    opts = parser.parse_args()
    if opts.out.exists():
        parser.error("--out must name a new file")
    sys.path.insert(0, str(gate.ROOT))
    from skill_engine.core import Router
    from skill_engine.retrieval import routing_profile

    options = dict(home=opts.home, agent="codex", workspace=opts.workspace, model=opts.model,
                   suites=[*gate.SUITES, "acceptance"])
    with routing_profile("next"):
        with patch.object(Router, "_rank", semantic_only):
            vectors = gate.run_worker(gate.ROOT, options)
        rules = gate.run_worker(gate.ROOT, dict(options, model=None))
        combined = gate.run_worker(gate.ROOT, options)
    for run in (vectors, rules):
        if any(run[key] != combined[key] for key in ("input_sha256", "code_sha256")):
            raise SystemExit("inputs changed during trial")
    report = {key: combined[key] for key in ("catalog_size", "input_sha256", "code_sha256")}
    for suite, hybrid in combined["suites"].items():
        result = report[suite] = {}
        for name, run in [("semantic", vectors), ("lexical", rules), ("hybrid", combined)]:
            row = run["suites"][suite]
            result[name] = {k: row[k] for k in ("correct", "total", "false_triggers", "policy_violations")}
            if name != "hybrid":
                result[name]["to_hybrid"] = gate.compare(row, hybrid)
        print(suite, {k:v["correct"] for k,v in result.items()})
    with opts.out.open("x") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
