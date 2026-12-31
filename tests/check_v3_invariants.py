"""Apply the frozen transformation set to the now-public v3 single-target tasks."""

import argparse
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_routing_invariants as runner
import quality_v3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=runner.ROOT)
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--workspace", type=Path, default=runner.ROOT / ".console")
    parser.add_argument("--model", type=Path, default=runner.ROOT / ".models/mini")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    for field in ("checkout", "workspace", "home", "model"):
        setattr(args, field, getattr(args, field).resolve())
    if args.out.exists() or args.out.is_symlink():
        parser.error("choose a new report file")
    _, batch = quality_v3.batch(quality_v3.V3)
    with patch.object(runner.quality_eval, "cases", return_value=batch):
        report = runner.check(args)
    report["source"] = quality_v3.V3
    with args.out.open("x", encoding="utf-8") as out:
        json.dump(report, out, ensure_ascii=False, indent=2)
        out.write("\n")
    for name, row in report["checks"].items():
        print(name, row["total"], dict(row["counts"]))


if __name__ == "__main__":
    main()
