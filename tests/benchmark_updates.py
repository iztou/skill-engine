"""Read-only fault injection against the live opt-in Codex pilot. No event logs or writes."""

import json
from pathlib import Path
import sys
from unittest.mock import patch

from benchmark_sections import CASES, ROOT
from skill_engine import variants
from skill_engine.sources import Registry
from skill_engine.service import Service
from skill_engine.workspace import WorkspaceView


def check():
    tasks = dict(CASES)
    w = WorkspaceView(ROOT / ".console")
    s = Service(Path.home() / ".skills-manager", "codex", model=ROOT / ".models/mini", workspace=w)
    rows = [
        r
        for r in Registry.read(w).data["sources"]
        if r.get("dynamic") and r["agents"] == ["codex"] and r["label"] in tasks
    ]
    assert len(rows) == len(tasks)

    def run(row):
        return s.call("route", dict(query=tasks[row["label"]], limit=1, read=True), record=False)

    orig = {r["label"]: run(r) for r in rows}
    assert all(v.get("origin", {}).get("label") == k and v["decision"] == "select" for k, v in orig.items())
    real = variants.checked_text
    passed = dict(normal=len(rows), unaffected=0, isolated=0)
    failures = []
    for row in rows:

        def check_text(path, fingerprint=""):
            if str(path) == row["path"]:
                raise ValueError("implementation changed")
            return real(path, fingerprint)

        with patch.object(variants, "checked_text", check_text):
            for other in rows:
                if other["name"] != row["name"]:
                    continue
                result = run(other)
                if row is other:
                    ok = result["decision"] == "blocked" and "document" not in result
                    passed["isolated"] += ok
                else:
                    baseline = orig[other["label"]]
                    ok = (
                        result.get("origin") == baseline["origin"]
                        and result.get("document") == baseline["document"]
                    )
                    passed["unaffected"] += ok
                if not ok:
                    failures.append((row["label"], other["label"], result.get("selected"), result["reason"]))
    print(json.dumps(dict(passed, failures=len(failures), examples=failures[:3]), ensure_ascii=False))
    return not failures


if __name__ == "__main__":
    sys.exit(int(not check()))
