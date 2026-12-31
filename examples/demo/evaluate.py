"""Check lexical routing on the four bundled skills without a persistent installation."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

DEMO = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(DEMO.parents[1]))

from skill_engine.retrieval import routing_profile
from skill_engine.service import Service
from skill_engine.workspace import Workspace


# Case ID, prompt, expected skill. None means the router should abstain.
CASES = (
    ("release", "Write release notes for the new Markdown export feature.", "release-notes"),
    ("migration", "Write an upgrade guide for a breaking change.", "upgrade-guide"),
    ("review", "Run a change review on this patch and flag missing tests.", "change-review"),
    ("crash", "Turn these crash logs into a reproducible bug report.", "bug-report"),
    ("translation", "Translate 'release notes' into Chinese.", None),
    ("arithmetic", "What is 23 + 14?", None),
)


def evaluate(library, cases):
    results = []
    with TemporaryDirectory(prefix="skill-engine-demo-") as temp, routing_profile("stable"):
        home = Path(temp)
        config = dict(schema=1, type="directory", library=str(library.resolve()), workspace="workspace")
        (home / "skill-engine.json").write_text(json.dumps(config), encoding="utf-8")
        engine = Service(home, workspace=Workspace(home / "workspace"))
        for name, query, expected in cases:
            reply = engine.call("route", dict(query=query, limit=1), record=False)
            decision, selected = reply["decision"], reply.get("selected")
            correct = decision == ("none" if expected is None else "select") and selected == expected
            results.append(dict(id=name, expected=expected, decision=decision,
                                selected=selected, reason=reply["reason"], correct=correct))
    negatives = [row for row in results if row["expected"] is None]
    return dict(correct=sum(row["correct"] for row in results), total=len(results),
                false_triggers=sum(row["selected"] is not None for row in negatives),
                no_skill_count=len(negatives), cases=results)


if __name__ == "__main__":
    report = evaluate(DEMO / "skills", CASES)
    print(json.dumps(report, indent=2))
    raise SystemExit(int(report["correct"] != report["total"]))
