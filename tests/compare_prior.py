"""Replay only the preceding frozen revision against the newly public cohort.

The primary comparison and first-attempt claim must already exist. This
secondary diagnostic cannot re-run the candidate or change a release gate.
"""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from holdout_round import harness


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--workspace", type=Path, default=ROOT / ".console")
    parser.add_argument("--model", type=Path, default=ROOT / ".models/mini")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    app = harness()
    if args.out.exists() or args.out.is_symlink() or app.reserved(args.out, HERE):
        parser.error("choose a fresh output path")
    pair, suite = app.evaluator(), app.CURRENT
    check = app.module("verify_routing_evidence")
    folder = ROOT / "reports" / app.VERSION
    prior = check.read(ROOT / "reports" / app.PREVIOUS / "freeze.json")
    frozen = check.read(folder / "freeze.json")
    check.paired(folder, pair, frozen, suite, True)
    digest, rows = pair.batch()
    key = pair.gate.fingerprint(rows)
    target = check.read(folder / "acceptance-first.json")["candidate"]["suites"][suite]
    options = dict(suite=suite, file_sha256=digest, batch_sha256=key, agent="codex",
                   home=str(args.home.resolve()), workspace=str(args.workspace.resolve()),
                   model=str(args.model.resolve()))
    arm = pair.v3.worker(args.prior.resolve(), options, "next")
    if (arm["input_sha256"] != frozen["input_sha256"] or arm["code_sha256"] != prior["code_sha256"]
            or arm["catalog_size"] != frozen["catalog_size"]):
        parser.error("previous version or current evaluation policy did not match")
    result = check.rescore(rows, arm["suites"][suite], suite, audit=True)
    comparison = pair.gate.compare(result, target)
    data = dict(kind="secondary", prior=prior["commit"], candidate=frozen["commit"], corpus_sha256=key,
                file_sha256=digest, worker=arm, comparison=comparison, diagnostics=pair.diagnostics(result))
    with args.out.open("x", encoding="utf-8") as out:
        json.dump(data, out, ensure_ascii=False, indent=2)
        out.write("\n")
    print(prior["version"], result["correct"], "of", len(rows), "policy", result["policy_violations"],
          "multi", result["multi"]["complete"], "unnecessary deliveries", result["negative"]["deliveries"])


if __name__ == "__main__":
    main()
