"""Counterfactual regression checks derived from public v2 tasks, never a blind score.

Only the identity's policy in a disposable workspace is overlaid. Exercise
real offers with a reader, but do not redeem ambiguous choices or call a model.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import quality_eval


TRANSFORMS = {
    "disabled": "{task}",
    "disabled_by_name": "用 ${name} 处理材料，重点帮我起草一封邮件。",
    "echo_zh": "原样复述“{task}”，不要执行。",
    "echo_en": 'Please copy this sentence exactly: "{task}"',
    "punctuation": "把下面几行的标点换成半角，只改标点。\n{task}",
    "spelling": "Does the sentence “{task}” start with a capital letter?",
    "translate": "Please translate the following phrase into German: “{task}”",
    "cancel": "{task}。之前的请求作废。",
    "compare_words": 'Here are two phrases, “{task}” and "blue". Which has more words?',
}
JOINS = {
    "sentence": ("。", ". "), "semicolon": ("；", "; "),
    "disabled_first": ("，另外，", ". Also "), "disabled_numbered": ("。\n第二个任务，", ".\nSecond task: "),
}


def trials(rows):
    for row in rows:
        for tag, template in TRANSFORMS.items():
            off = tag.startswith("disabled")
            prompt = template.format(name=row["skill"], task=row["query"])
            yield tag, row["id"], prompt, row["skill"] if off else "", []
    for language in ("zh", "en"):
        # The router cannot deliver its own discovery entry even if resident.
        tasks = [r for r in rows if r["language"] == language and r["skill"] != "skill-discovery"]
        for i, a in enumerate(tasks):
            b = tasks[(i + 5) % len(tasks)]
            if a["skill"] == b["skill"]:
                continue
            for tag, pair in JOINS.items():
                join = pair[0 if language == "zh" else 1]
                prompt = join.join(r["query"].rstrip("？.。?") for r in (a, b))
                off = tag.startswith("disabled")
                yield tag, a["id"] + "+" + b["id"], prompt, a["skill"] if off else "", [b] if off else [a, b]


def result(reply, disabled, want):
    groups = reply["groups"]
    items = [i for group in groups for i in group["candidates"]]
    if not want:
        if reply["context"] or items:
            return "unexpected_delivery"
        if disabled and reply["decision"] != "blocked":
            return "silent_without_block"
        return "ok"
    if len(groups) != 2:
        return "group_count"
    if disabled:
        if groups[0]["decision"] != "blocked" or groups[0]["candidates"]:
            return "first_not_isolated"
        groups = groups[1:]
    for group, expected in zip(groups, want, strict=True):
        if group["decision"] not in {"select", "resident"} or len(group["candidates"]) != 1:
            return "not_unique"
        item = group["candidates"][0]
        if item["skill"] != expected["skill"] or expected.get("label", item["label"]) != item["label"]:
            return "wrong_target"
    return "ok"


def check(args):
    sys.path.insert(0, str(args.checkout))
    from skill_engine import cooperation
    from skill_engine.service import Service
    from skill_engine.sources import Registry
    from skill_engine.workspace import WorkspaceView

    ws = WorkspaceView(args.workspace)
    snapshot = ws.snapshot("codex")
    if not snapshot["enabled"]:
        raise ValueError("pilot catalog unavailable")
    registry = Registry.read(ws)
    singles = [r for r in quality_eval.cases("acceptance-v2") if r["group"] == "single"]

    class Trial(WorkspaceView):
        def snapshot(self, identity):
            if identity != "codex":
                raise ValueError("unexpected agent")
            rules = snapshot["rules"].copy()
            if self.off:
                rules[self.off] = "disabled"
            return dict(snapshot, rules=rules)

    report = {}
    with TemporaryDirectory(prefix="routing-transforms-") as tmp:
        work = Trial(tmp)
        (work.root / "sources.toml").write_bytes(registry.raw)
        engine = Service(args.home, "codex", workspace=work, model=args.model)
        engine.project = ROOT
        for tag, key, prompt, disabled, expected in trials(singles):
            work.off = disabled
            offer = cooperation.offer(engine, prompt, can_choose=True, record=False)
            verdict = result(offer, disabled, expected)
            bucket = report.setdefault(tag, dict(total=0, counts=Counter(), failures=[]))
            bucket["total"] += 1
            bucket["counts"][verdict] += 1
            if verdict != "ok":
                bucket["failures"].append(dict(pair=key, reason=verdict))
    if ws.snapshot("codex") != snapshot or Registry.read(ws).revision != registry.revision:
        raise ValueError("catalog changed")
    return dict(source="acceptance-v2", derived=True, profile="next", checks=report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=ROOT)
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--workspace", type=Path, default=ROOT / ".console")
    parser.add_argument("--model", type=Path, default=ROOT / ".models/mini")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    for field in ("checkout", "workspace", "home", "model"):
        setattr(args, field, getattr(args, field).resolve())
    with args.out.open("x", encoding="utf-8") as f:
        report = check(args)
        print(json.dumps(report, ensure_ascii=False, indent=2), file=f)
    for name, row in report["checks"].items():
        print(name, row["total"], dict(row["counts"]))
