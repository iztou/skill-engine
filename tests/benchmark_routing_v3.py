"""Compare the same cooperative desktop protocol in two checkouts, with no LLM requests."""

import argparse
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark_profiles as profiles


def benchmark(args):
    # Reuse the frozen sampler, timers, fresh subprocess and accounting code.
    # Its original "baseline" starts stable. Both revisions here must negotiate next.
    original = profiles.engine

    def cooperative_engine(arm, checkout, config, work):
        return original("cooperative", checkout, config, work)

    with patch.object(profiles, "engine", cooperative_engine):
        report = profiles.benchmark(args)
    report.update(baseline="external_checkout_cooperative", candidate="current_checkout_cooperative")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, default=profiles.ROOT / ".console")
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--model", type=Path, default=profiles.ROOT / ".models/mini")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cold-runs", type=int, default=5)
    parser.add_argument("--smoke", type=int, default=0)
    args = parser.parse_args()
    if args.cold_runs < 1 or not 0 <= args.smoke <= sum(profiles.QUOTAS.values()):
        parser.error("invalid sample size")
    if args.out.exists() or args.out.is_symlink() or not args.out.parent.is_dir():
        parser.error("choose a new output file")
    for key in ("baseline", "home", "model", "workspace"):
        setattr(args, key, getattr(args, key).resolve())
    if not (args.baseline / "skill_engine/desktop_session.py").is_file():
        parser.error("a cooperative baseline checkout is required")
    report = benchmark(args)
    with args.out.open("x", encoding="utf-8") as out:
        json.dump(report, out, ensure_ascii=False, indent=2)
        out.write("\n")
    print(report["warm_p95"])
    return int(any(
        arm[phase][metric] for arm in report["profiles"].values() for phase in ("cold", "warm")
        for metric in ("fail_open", "event_missing", "read_errors", "initial_missing", "read_missing")
    ))


if __name__ == "__main__":
    raise SystemExit(main())
