"""Development contrast pairs. Run in an isolated interpreter, never on a live model."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
CASES = ("conversation.tsv", "indirect.tsv")


def entries():
    for file in CASES:
        with (ROOT / "tests/quality" / file).open(encoding="utf-8") as stream:
            for group, number, expected, prompt in csv.reader((s for s in stream if not s.startswith("#")), delimiter="\t"):
                yield group + "-" + number, group, [] if expected == "-" else expected.split("+"), prompt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=ROOT)
    parser.add_argument("--workspace", type=Path, default=ROOT / ".console")
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--model", type=Path, default=ROOT / ".models/mini")
    parser.add_argument("--lexical", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.checkout.resolve()))
    from skill_engine.cooperation import _batch
    from skill_engine.retrieval import routing_profile
    from skill_engine.service import Service
    from skill_engine.workspace import WorkspaceView

    service = Service(args.home, "codex", model=None if args.lexical else args.model,
                      workspace=WorkspaceView(args.workspace.resolve()), source="desktop")
    rows = list(entries())
    if len(rows) != 212 or len({key for key, *_ in rows}) != len(rows):
        raise ValueError("incomplete or duplicate development set")
    totals, passed, mistakes = Counter(), Counter(), {}
    with routing_profile("next"):
        router = service.router()
        available = {s.name for s in router.catalog.skills if router.state(s).allowed}
        for key, group, expected, text in rows:
            if set(expected) - available:
                raise ValueError("missing test capability")
            batch, omitted = _batch(router, text, None, (), True, "summary")
            actual = [(kind, [opt.skill.name for opt in options])
                      for _, (kind, _, options) in batch if kind != "none"]
            names = [items[0] if kind in ("resident", "select") and len(items) == 1 else kind
                     for kind, items in actual]
            totals[group] += 1
            if not omitted and names == expected:
                passed[group] += 1
            else:
                mistakes[key] = dict(actual=actual, omitted=omitted)
    report = dict(development=True, profile="next", retrieval="lexical" if args.lexical else "hybrid",
                  corpus_sha256=sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest(),
                  total=len(rows), correct=sum(passed.values()), sizes=totals, passed=passed, failures=mistakes)
    with args.out.open("x") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(report["correct"], "/", len(rows), dict(passed))


if __name__ == "__main__":
    main()
