"""Isolate deferred versus pre-connection indexing with the same checkout and policy.

Each measurement starts a fresh interpreter and index. No installed hook, live
console writes, model account, or active desktop thread is needed.
"""

import argparse
import json
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT)]

from benchmark_profiles import snapshot

PROMPTS = (
    "用 Qoder 开发一个日历插件，应该装在哪个目录？",
    "Which arrangement would you recommend for the device I'm packing up?",
    "When I have to start in another development session, write a handoff note with current progress.",
    "what do you think of this solution?",
)


def sample(mode, home, model, workspace):
    from skill_engine import desktop_session
    from skill_engine.cooperation import offer
    from skill_engine.service import Service
    from skill_engine.workspace import Workspace

    source = Workspace(workspace)
    start = perf_counter()
    host = Service(home, "codex", workspace=source, source="desktop", model=model, cache=workspace / "vectors")
    host.project = ROOT
    ready = perf_counter()
    if mode == "deferred":
        with patch.object(host.index, "prepare", return_value=None):
            bound = desktop_session.connect(host, secrets.token_hex(16))
    else:
        bound = desktop_session.connect(host, secrets.token_hex(16))
    connected = perf_counter()
    before = source.events.page()["total"]
    decisions, elapsed = [], []
    for prompt in PROMPTS:
        t = perf_counter()
        answer = offer(bound, prompt, can_choose=True, record=False)
        elapsed.append(round(1000 * (perf_counter() - t), 2))
        decisions.append(answer["decision"])
    if source.events.page()["total"] != before or host.index.action_vectors is None:
        raise RuntimeError("expected no persistent route and at least one semantic request")
    return dict(construct_ms=round(1000 * (ready - start), 2), connect_ms=round(1000 * (connected - ready), 2),
                decisions=decisions, request_ms=elapsed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--workspace", type=Path, default=ROOT / ".console")
    parser.add_argument("--model", type=Path, default=ROOT / ".models/mini")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if args.runs < 1 or args.out.exists():
        parser.error("a positive repeat count and a fresh output file are required")
    samples = {"deferred": [], "prepared": []}
    policies, decisions = set(), set()
    for i in range(args.runs):
        for mode in (reversed(samples) if i % 2 else samples):
            with TemporaryDirectory() as folder:
                clone = Path(folder) / "workspace"
                policies.add(snapshot(args.workspace, clone))
                command = [sys.executable, "-I", "-B", __file__, "_sample", mode, args.home, args.model, clone]
                row = json.loads(subprocess.check_output(command, timeout=90))
                samples[mode].append(row)
                decisions.add(tuple(row["decisions"]))
    if len(policies) != 1 or len(decisions) != 1:
        raise RuntimeError("the two modes did not see the same policy or produce stable decisions")
    with args.out.open("x", encoding="utf-8") as out:
        json.dump(dict(policy_sha256=policies.pop(), runs=args.runs, samples=samples), out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    if sys.argv[1:2] == ["_sample"]:
        print(json.dumps(sample(sys.argv[2], *map(Path, sys.argv[3:]))))
    else:
        main()
