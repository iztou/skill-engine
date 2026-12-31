"""Score the two real-library suites without writing prompts to a cache."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skill_engine.service import Service


def measure(service, rows):
    counts = dict(correct=0, positives=0, top3=0, selected_correctly=0,
                  wrong_selection=0, missed=0, skipped_correctly=0)
    for query, want in rows:
        r = service.call("route", {"query": query})
        choice = r.get("selected")
        counts["positives"] += bool(want)
        counts["top3"] += bool(want) and want in [x["name"] for x in r["matches"]]
        if want and choice == want:
            counts["selected_correctly"] += 1
        elif not want and r["decision"] == "none":
            counts["skipped_correctly"] += 1
        else:
            counts["wrong_selection" if choice else "missed"] += 1
            print(f"  expected {want or 'none'}, got {choice or r['reason']}")
            continue
        counts["correct"] += 1
    return counts


if __name__ == "__main__":
    home = Path.home() / ".skills-manager"
    for name, options in [("lexical", {}), ("hybrid", {"model": ROOT / ".models/mini",
                                                     "cache": ROOT / ".cache"})]:
        handle = Service(home, **options)
        for filename in ("phase2_tasks.json", "unseen.json", "phase3_blind.json"):
            test = json.loads((ROOT / "tests" / filename).read_text())
            print(name, filename, len(test), measure(handle, test))
