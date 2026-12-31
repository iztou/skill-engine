"""Explicit real-library replay. No writes, no skill commands or real task execution."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import time
from statistics import median

root = Path(__file__).resolve().parents[1]
cli = root / "dist/skill-engine.pyz"
cases = json.loads((root / "tests/tasks.json").read_text())
times = []


def run(task, *options):
    start = time.perf_counter()
    r = subprocess.run([sys.executable, "-I", str(cli), "route", "-", "--read", *options],
                       cwd=temp, input=task, capture_output=True, text=True, timeout=10)
    times.append((time.perf_counter() - start) * 1000)
    if r.returncode:
        raise RuntimeError(r.stderr)
    return json.loads(r.stdout)


def check(result, wanted, decision):
    assert result["decision"] == decision, (wanted, result["decision"], result["reason"])
    assert result.get("selected", "") == wanted, (wanted, result.get("selected"))
    if decision == "select":
        doc = result["document"]
        assert doc["content"].encode() == Path(doc["source"]).read_bytes()
    else:
        assert "document" not in result


with tempfile.TemporaryDirectory() as temp:
    for group, pairs in cases.items():
        for query, wanted in pairs:
            check(run(query), wanted, "select" if wanted else "none")
        print(f"{group}: {len(pairs)} passed")
    for agent in ("codex", "codex-pilot", "dsh", "pi", "kimi", "demo", "new-agent"):
        decisions = []
        for query, expected in cases["implicit/controls"]:
            args = ["--agent", agent.removesuffix("-pilot")]
            if agent in ("codex-pilot", "demo"):
                args.extend(["--policy", str(root / "examples/pilot.toml")])
            r = run(query, *args)
            d = r["decision"]
            decisions.append(d)
            if agent == "codex":
                assert d == "blocked" and r["reason"] == "codex_disabled"
            elif agent in ("codex-pilot", "new-agent"):
                assert d == "select"
            elif agent == "demo":
                assert d == {"modeldial": "select", "using-git-worktrees": "resident",
                             "fact-checker": "blocked"}[expected]
            else:
                assert d in ("resident", "select")
            check(r, "" if d == "blocked" else expected, d)
        print(agent, *decisions)
print(f"{len(times)} calls, median {median(times):.1f} ms")
