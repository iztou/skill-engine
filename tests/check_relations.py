"""Paired development checks for parent, sibling, reverse order and incidental use.

Run with -IB against a copied workspace. The disabled overlays are in-memory,
the summaries issue no choice references, and no live events are recorded.
"""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CORPUS = HERE / "quality" / "relations.tsv"
sys.path.insert(0, str(HERE))
from check_task_dependencies import IDENTIFIER, observe


def cases(path=CORPUS):
    rows, seen = {}, set()
    with path.open(encoding="utf-8") as stream:
        for kind, key, labels, text in csv.reader(stream, delimiter="\t", quoting=csv.QUOTE_NONE):
            group = rows.setdefault(key, {})
            if not text.strip() or text.casefold() in seen or kind in group:
                raise ValueError("blank or repeated case")
            seen.add(text.casefold())
            group[kind] = ([] if labels == "-" else labels.split("+"), text)
    if set(rows) != {f"{i:02}" for i in range(1, 41)}:
        raise ValueError("expected 40 contrast sets")
    for key, group in rows.items():
        if set(group) != {"support", "sibling", "reverse", "mention"}:
            raise ValueError("missing relation")
        pair = group["sibling"][0]
        if (len(pair) != 2 or pair[0] == pair[1] or not all(IDENTIFIER.fullmatch(n) for n in pair)
                or group["support"][0] != pair[:1] or group["reverse"][0] != pair[::-1] or group["mention"][0]):
            raise ValueError("mismatched roles")
        for kind, (wants, text) in group.items():
            yield kind + "-" + key, kind, wants, text, tuple(pair)


def overlays(kind, pair):
    """Test both directions. The helper must not replace or veto a parent."""
    yield "", ()
    if kind != "mention":
        yield "blocked_", pair[:1]
        yield "blocked_b_", pair[1:]
        yield "blocked_both_", pair


def check(args):
    sys.path.insert(0, str(args.checkout.resolve()))
    from skill_engine import semantic
    from skill_engine.retrieval import norm, routing_profile
    from skill_engine.service import Service
    from skill_engine.workspace import WorkspaceView

    counts, errors = {}, {}
    with routing_profile("next"):
        service = Service(args.home, "codex", workspace=WorkspaceView(args.workspace),
                          source="desktop", model=None if args.lexical else args.model)
        service.project = ROOT
        router = service.router()
        if router is None:
            raise ValueError("test identity paused")
        usable = {s.name: s for s in router.catalog.skills if router.state(s).allowed}
        for key, kind, wants, text, pair in cases():
            if set(pair) - usable.keys():
                raise ValueError("unknown test role")
            for prefix, locked in overlays(kind, pair):
                bucket = prefix + kind
                overlay = {norm(name): "disabled" for name in locked}
                with patch.dict(router.state.rules, overlay), semantic.vector_scope():
                    if any(router.state(usable[name]).allowed for name in locked):
                        raise ValueError("disabled rule was not applied")
                    groups, omitted = observe(router, text)
                    expected = []
                    for name in wants:
                        if name in locked:
                            expected.append(("blocked", [], False))
                        else:
                            mode = "resident" if router.state(usable[name]).mode == "resident" else "select"
                            expected.append((mode, [name], mode == "select"))
                actual = [(g["kind"], g["names"], bool(g["summary_bytes"])) for g in groups]
                passed = expected == actual and not omitted
                tally = counts.setdefault(bucket, Counter())
                tally["total"] += 1
                tally["correct"] += passed
                if not passed:
                    errors.setdefault(bucket, {})[key] = dict(actual=groups, omitted=omitted)
                if locked:
                    tally["missing_block"] += actual.count(("blocked", [], False)) < len(set(wants) & set(locked))
                    tally["unexpected_offer"] += any(x not in expected for x in actual if x[1] or x[2])
                    tally["missing_sibling"] += any(x not in actual for x in expected if x[1])
    return dict(development=True, profile="next", retrieval="lexical" if args.lexical else "hybrid",
                corpus_sha256=sha256(CORPUS.read_bytes()).hexdigest(), counts=counts, failures=errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=ROOT)
    parser.add_argument("--workspace", type=Path, default=ROOT / ".console")
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--model", type=Path, default=ROOT / ".models/mini")
    parser.add_argument("--lexical", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists() or args.out.is_symlink():
        parser.error("choose an unused output file")
    with TemporaryDirectory() as temp, patch.dict(os.environ, HOME=temp, CODEX_HOME=str(Path(temp) / ".codex")):
        result = check(args)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    for kind, tally in result["counts"].items():
        print(kind, dict(tally))


if __name__ == "__main__":
    main()
