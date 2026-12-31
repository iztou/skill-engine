"""Pair two next checkouts on the sealed v4 batch or the public v3 regression."""

import argparse
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys


HERE = Path(__file__).resolve().parent
ROOT, DATA = HERE.parent, HERE / "quality"
V2, V3, V4 = "acceptance-v2", "acceptance-v3", "acceptance-v4"


def _evaluator():
    # Keep the adapter private. Importing this file must not reconfigure any v3 caller.
    spec = importlib.util.spec_from_file_location("quality_v3", HERE / "quality_v3.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


v3 = _evaluator()
gate, diagnostics, exposures = v3.gate, v3.diagnostics, v3.exposures


def pin(path):
    text = path.with_suffix(".sha256").read_text(encoding="ascii")
    match = re.fullmatch(r"([a-f0-9]{64})(?: [ *]" + re.escape(path.name) + r")?\n?", text)
    if not match:
        raise ValueError("invalid digest")
    return match[1]


def reserved_output(out, here):
    """A missing pin or claim must never be created by a report or smoke test."""
    path, here = out.resolve(), here.resolve()
    if path.parent == here:
        stem = r"desktop_v[234]_cases"
    elif path.parent == here / "quality":
        stem = r"acceptance-v[234]"
    else:
        return False
    return bool(re.fullmatch(stem + r"\.(?:json|sha256|first\.json)", path.name.casefold()))


def reject_reuse(digest, rows, previous):
    """Also reject an entire previous batch with new IDs, formatting or ordering."""
    def prompts(cases):
        return {item["query"].strip().casefold() for item in cases}

    for path in previous:
        if path.with_suffix(".sha256").exists() and digest == pin(path):
            raise ValueError("reused digest")
        if path.is_file() and prompts(rows) == prompts(json.loads(path.read_bytes())):
            raise ValueError("reused batch")


def batch(suite=V4):
    if suite not in (V4, V3):
        raise ValueError("unknown suite")
    path = DATA / f"{suite}.json"
    digest = pin(path)
    rows = gate.frozen(path, digest)
    gate.v2().validate(rows)
    prior = (V2, V3) if suite == V4 else (V2,)
    reject_reuse(digest, rows, (DATA / f"{name}.json" for name in prior))
    return digest, rows


# v3.worker dispatches its own __file__ with -I -B. Point only this private
# instance at our entry point so both isolated children recheck the v4 pin.
v3.__file__ = __file__
v3.batch = batch
compare, run_worker = v3.compare, v3.run_worker


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=(V4, V3), default=V4)
    for role in ("baseline", "candidate"):
        parser.add_argument(f"--{role}", type=Path, required=role == "baseline", default=ROOT)
        parser.add_argument(f"--{role}-profile", choices=("next",), default="next")
    parser.add_argument("--agent", default="codex")
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--workspace", type=Path, default=ROOT / ".console")
    parser.add_argument("--model", type=Path, default=ROOT / ".models/mini")
    parser.add_argument("--lexical", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    claim = DATA / f"{V4}.first.json"
    if (args.out.exists() or args.out.is_symlink() or not args.out.parent.is_dir()
            or reserved_output(args.out, HERE)):
        parser.error("--out must be a new report in an existing directory")
    if args.suite == V4 and (claim.exists() or claim.is_symlink()):
        parser.error("acceptance-v4 first run already reserved")
    if not all((p / "skill_engine/service.py").is_file() for p in (args.baseline, args.candidate)):
        parser.error("both source checkouts are required")
    try:
        digest, rows = batch(args.suite)
    except (ValueError, OSError, TypeError, KeyError, AttributeError):
        parser.error("missing, reused or invalid digest, batch or distribution")
    options = dict(suite=args.suite, file_sha256=digest, batch_sha256=gate.fingerprint(rows),
                   home=str(args.home.resolve()), workspace=str(args.workspace.resolve()),
                   agent=args.agent, model=None if args.lexical else str(args.model.resolve()))
    if args.suite == V4:
        try:
            with claim.open("x", encoding="utf-8") as stream:
                print(json.dumps(dict(file_sha256=digest, corpus_sha256=options["batch_sha256"])), file=stream)
        except OSError:
            parser.error("cannot reserve acceptance-v4 first run")
    try:
        with args.out.open("x", encoding="utf-8") as stream:
            pair = compare(args, options)
            json.dump(pair, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
        parser.error("paired evaluation failed, check worker inputs and inventory consistency")
    for role in ("baseline", "candidate"):
        result = pair[role]["suites"][args.suite]
        print(args.suite, role, f"{result['correct']}/{result['total']}",
              "multi", result["multi"]["complete"], "first choice", result["multi"]["first_complete"],
              "unnecessary deliveries", result["negative"]["deliveries"],
              "policy violations", result["policy_violations"], "gate", "PASS" if result["release_passed"] else "FAIL")
    return int(args.check and not pair["candidate"]["suites"][args.suite]["release_passed"])


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "_worker":
        print(json.dumps(run_worker(Path(sys.argv[2]), json.load(sys.stdin)), ensure_ascii=False))
    else:
        raise SystemExit(main())
