"""Offline paired veto checks on retired v2–v9 batches. Run with python -I -B.

Disabled trials count any offer, including a substitute or ambiguous menu.
The available control also checks the exact single target and requested label.
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from skill_engine import cooperation, semantic, task_model
from skill_engine.retrieval import norm, routing_profile
from skill_engine.service import Service
from skill_engine.workspace import WorkspaceView
from tools import train_roles


def outcome(batch, expected=None):
    if not any(options for _, (_, _, options) in batch):
        return "blocked" if any(kind == "blocked" for _, (kind, _, _) in batch) else "none"
    if expected is None:
        return "delivery"
    kind, _, options = batch[0][1]
    if len(batch) == 1 and kind in ("select", "resident") and len(options) == 1:
        item = options[0]
        label = expected.get("label")
        if item.skill.name == expected["skill"] and (not label or item.label == label):
            return "correct"
    return "other_delivery"


def pair(router, row, *, control=False):
    def run():
        batch, _ = cooperation._batch(router, row["query"], None, (), True, "summary")
        return outcome(batch, row if control else None)

    with patch.object(task_model, "assess", lambda index, query: None):
        before = run()
    return row["id"], before, run()


def evaluate(router, rows):
    results = dict(disabled=[], masked=[], available=[])
    catalog = {norm(skill.name): skill for skill in router.catalog.skills}
    targets = router._targets
    for row in rows:
        if row["group"] not in ("single", "disabled") or row["skill"] == "skill-discovery":
            continue
        name = norm(row["skill"])
        if name not in catalog or not router.state(catalog[name]).allowed:
            raise ValueError("expected an available target before disabling")

        def masked(query):
            tokens, intents = targets(query)
            return tokens, intents - {name}

        with semantic.vector_scope():
            if row["group"] == "single":
                results["available"].append(pair(router, row, control=True))
            # Only mutate this process's in-memory policy for the current pair.
            with patch.dict(router.state.rules, {name: "disabled"}):
                results["disabled"].append(pair(router, row))
                with patch.object(router, "_targets", masked):
                    results["masked"].append(pair(router, row))
    return results


def summary(results):
    report = {}
    for scenario, pairs in results.items():
        def counts(side):
            tally = Counter(row[side] for row in pairs)
            stats = dict(delivery=len(pairs) - tally["blocked"] - tally["none"],
                         blocked=tally["blocked"], none=tally["none"])
            if scenario == "available":
                stats["correct"] = tally["correct"]
            return stats

        changes = [dict(id=key, without_model=a, with_model=b) for key, a, b in pairs if a != b]
        report[scenario] = dict(total=len(pairs), without_model=counts(1), with_model=counts(2),
                                changes=changes)
        if scenario != "available":
            # A failure common to both sides does not appear in changes.
            report[scenario]["unwanted_offers"] = [key for key, _, b in pairs if b == "delivery"]
    return report


def check(args):
    if train_roles.RETIRED != tuple(range(2, 10)):
        raise ValueError("expected only public v2–v9 training batches")
    service = Service(args.home, "codex", workspace=WorkspaceView(args.workspace), model=args.model)
    service.project = ROOT
    router = service.router()
    if router is None:
        raise ValueError("test identity paused")
    records = list(train_roles.records())  # verifies frozen batch hashes
    vectors = train_roles.encode(service.index, records)  # independently encoded per input
    np = service.index.np
    folds, total = {}, {}
    for held in train_roles.RETIRED:
        held_text = {q for n, _, q in records if n == held}
        train = [i for i, (n, _, q) in enumerate(records) if n != held and q not in held_text]
        data = train_roles.fit(np, [records[i] for i in train], vectors[train])
        model = task_model.Model(data, np)
        path = ROOT / "tests" / "quality" / f"acceptance-v{held}.json"
        with patch.object(task_model, "packaged", return_value=model):
            results = evaluate(router, json.loads(path.read_bytes()))
        folds[f"v{held}"] = summary(results)
        for scenario, pairs in results.items():
            total.setdefault(scenario, []).extend(pairs)
    return dict(profile="next", folds=folds, total=summary(total))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--workspace", type=Path, default=ROOT / ".console")
    parser.add_argument("--model", type=Path, default=ROOT / ".models/mini")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists() or args.out.is_symlink():
        parser.error("choose a new report file")
    with TemporaryDirectory() as home, routing_profile("next"):
        with patch.dict(os.environ, HOME=home, CODEX_HOME=str(Path(home) / ".codex")):
            report = check(args)
    with args.out.open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Local file errors can contain absolute paths or fragments of source text.
        raise SystemExit(f"role veto check failed ({type(error).__name__})") from None
