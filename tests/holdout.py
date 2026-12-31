"""Run a sealed v5 pair, a desktop first pass, or offline verification. No actions on import.

The v3 judges, their v4 adapter and the original transcripts remain frozen.
Only private instances of those modules receive different input paths.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT, DATA = HERE.parent, HERE / "quality"
VERSION, PREVIOUS = "v5", "v4"
CURRENT, PUBLIC = "acceptance-" + VERSION, "acceptance-" + PREVIOUS
PRIORS = ("v2", "v3", PREVIOUS)

# Applied only to the public single-outcome corpus. No changes to the prior
# transformations or to the independent scores.
SCOPE = {
    "disabled_identifier": "请用“${name}”审查代码。",
    "disabled_backticks": "Use `${name}` to review this patch.",
    "disabled_reference": "Use ${name}. Inspect the material with it.",
    "disabled_heading": "使用 ${name} 完成以下任务。请给领导写一封邮件。",
    "inline_summary": "Summarize the following passage in one sentence: {task}",
    "inline_list": "请把下文整理成列表：{task}",
    "inline_translate": "请把下面的句子翻译成意大利文：{task}",
    "inline_reading": "The note reads: {task} What does the sign say?",
}
LINKS = {
    "heading": ("。第三方项目另有一个任务，请另外处理：", ". A separate project also needs this: "),
    "disabled_heading_pair": ("。\n第二项，", ".\nSecond task: "),
}


def module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    value = importlib.util.module_from_spec(spec)
    before = sys.path[:]
    sys.path[:0] = [str(HERE), str(ROOT)]
    try:
        spec.loader.exec_module(value)
    finally:
        sys.path[:] = before
    return value


def reserved(path, here):
    path, here = path.resolve(), here.resolve()
    return (path.parent in (here, here / "quality")
            and re.fullmatch(r"(desktop_v\d+_cases|acceptance-v\d+)\.(json|sha256|first\.json)", path.name.casefold()))


def evaluator():
    pair = module("quality_v4")

    def batch(suite=CURRENT):
        if suite not in (CURRENT, PUBLIC):
            raise ValueError("unknown suite")
        path = DATA / (suite + ".json")
        digest = pair.pin(path)
        rows = pair.gate.frozen(path, digest)
        pair.gate.v2().validate(rows)
        pair.reject_reuse(digest, rows, (DATA / f"acceptance-{version}.json"
                                         for version in PRIORS if "acceptance-" + version != suite))
        return digest, rows

    pair.V4, pair.V3 = CURRENT, PUBLIC
    pair.v3.__file__ = __file__
    pair.batch = pair.v3.batch = batch
    pair.reserved_output = reserved
    pair.__doc__ = f"Run {CURRENT} once, or replay {PUBLIC}. A failed claim is never retried."
    return pair


def desktop():
    judge = module("replay_desktop_v3")
    pins = module("quality_v4")

    class Paths:
        def __truediv__(self, name):
            if name not in ("desktop_v3_cases.json", "desktop_v3_cases.first.json"):
                raise ValueError("unexpected case path")
            return HERE / name.replace("v3", VERSION)

    # Use a bare digest. The frozen judge also validates the file and distribution.
    validate, replay = judge.batch, judge.run

    def batch():
        digest, cases = validate()
        pins.reject_reuse(digest, cases, (HERE / f"desktop_{version}_cases.json" for version in PRIORS))
        return digest, cases

    def run(root, out, *, smoke=False, previous=None):
        if reserved(out, HERE):
            raise ValueError("reserved desktop output")
        return replay(root, out, smoke=smoke, previous=previous)

    judge.HERE, judge.batch, judge.run = Paths(), batch, run
    judge.__doc__ = judge.__doc__.replace("v3 first run", VERSION + " first run")
    return judge


def transforms(scope=False):
    runner = module("check_v3_invariants")
    runner.quality_v3 = evaluator()
    runner.__doc__ = f"Replay transformations of the public {PUBLIC} tasks."
    if scope:
        rules = runner.runner
        with patch.object(rules, "TRANSFORMS", SCOPE), patch.object(rules, "JOINS", LINKS):
            runner.main()
    else:
        runner.main()


def verify(checkout=False):
    evidence = module("verify_routing_evidence")
    folder = ROOT / "reports" / VERSION
    count = evidence.manifest(folder)
    pair, judge = evaluator(), desktop()
    frozen = evidence.read(folder / "freeze.json")
    evidence.freeze(frozen, judge, checkout)
    first = evidence.paired(folder, pair, frozen, CURRENT, True)
    replay = evidence.paired(folder, pair, frozen, PUBLIC, False)
    prior = evidence.history(folder, frozen)
    # The two commands are intentionally separate. The archive contains
    # their union and every pair must account for exactly one outcome.
    rules = sys.modules["check_routing_invariants"]
    with patch.dict(rules.TRANSFORMS, SCOPE), patch.dict(rules.JOINS, LINKS):
        derived = evidence.transforms(folder, pair, PUBLIC)
    live = evidence.desktop_first(folder, judge, frozen, VERSION)
    checks = dict(independent=first["passed"], desktop_first=live["passed"], history=prior["regression"]["passed"])
    return dict(round=VERSION, evidence_valid=True, checkout_verified=checkout, checksums_verified=count,
                acceptance_first=first, public_replay=replay, history=prior, transforms=derived, desktop=live,
                checks=checks, passed=all(checks.values()))


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "_worker":
        print(json.dumps(evaluator().run_worker(Path(sys.argv[2]), json.load(sys.stdin)), ensure_ascii=False))
        return 0
    commands = {"score", "desktop", "transforms", "scope", "verify"}
    parser = argparse.ArgumentParser(description=__doc__)
    if len(sys.argv) < 2 or sys.argv[1] not in commands:
        parser.add_argument("command", choices=sorted(commands))
        parser.parse_args()
    mode = sys.argv.pop(1)
    if mode == "score":
        return evaluator().main()
    if mode == "desktop":
        sys.path[:0] = [str(HERE), str(ROOT)]
        return desktop().main()
    if mode in {"transforms", "scope"}:
        return transforms(scope=mode == "scope")
    parser.add_argument("--verify-checkout", action="store_true")
    parser.add_argument("--require-pass", action="store_true")
    args = parser.parse_args()
    try:
        result = verify(args.verify_checkout)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        parser.error(str(exc) if str(exc).startswith("inconsistent evidence:") else type(exc).__name__)
    print(json.dumps(result))
    return int(args.require_pass and not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
