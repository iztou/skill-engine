"""Verify archived evidence offline, without any agent, model, tool dispatch or workspace writes."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

import quality_eval as gate

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports/v2"
SUITE = "acceptance-v2"
DIGESTS = {
    "acceptance-first": "a9da2b1ab9a5179d46c4a82f4f56e81b8f7b2f8de8444d57efda35c2c394ed68",
    "legacy-candidate": "1fc5097949d0a4af56b0893419b40d4473799dd78c81473d4a51691f44fa26c1",
}
BYTE_FIELDS = (
    "verified_bytes",
    "returned_bytes",
    "pending_bytes",
    "index_bytes",
    "summary_bytes",
)
GROUPS = {
    "single": "单目标",
    "multi": "多目标",
    "none": "无需",
    "disabled": "禁用",
    "stale": "失效",
}
DECISIONS = {
    "select": "选读",
    "resident": "常驻",
    "ambiguous": "歧义",
    "none": "跳过",
    "blocked": "拦截",
}


def require(ok, label):
    if not ok:
        raise ValueError(f"inconsistent evidence: {label}")


def report(name):
    data = (REPORTS / f"{name}.json").read_bytes()
    if name in DIGESTS:
        require(sha256(data).hexdigest() == DIGESTS[name], name)
    return json.loads(data)


def check_bytes(row):
    initial, extra = row["initial_bytes"], row["extra_bytes"]
    require(0 <= initial <= 6000 and 0 <= extra <= 12000, "context budgets")
    require(all(row[f] >= 0 for f in BYTE_FIELDS), "negative amount")
    require(initial + extra == sum(row[f] for f in BYTE_FIELDS), "byte total")
    require(row["source_bytes"] - initial - extra == row["saved_bytes"], "net savings")


def desktop_gate(first, thresholds):
    good = Counter(first["passed"])
    return (
        first["mode"] == "first"
        and good["choice"] >= thresholds["choice_min"]
        and good["multi"] >= thresholds["multi_min"]
        and good["single"] + good["choice"] + good["multi"]
        >= thresholds["positive_min"]
        and good["none"] + good["blocked"] == thresholds["clean_controls"]
    )


def desktop(mode):
    data = report("desktop-" + mode)
    tasks = gate.frozen(ROOT / "tests/desktop_v2_cases.json", data["frozen"])
    rows = data["results"]
    expected = [t for t in tasks if mode == "first" or t["group"] == "multi"]
    require(
        data["mode"] == mode and data["archived"] == len(expected) == len(rows),
        "desktop mode/count",
    )
    for case, r in zip(expected, rows, strict=True):
        check_bytes(r)
        targets = sorted([t["skill"], t["label"]] for t in case["targets"])
        require(
            r["archived"]
            and r["id"] == case["id"]
            and r["group"] == case["group"]
            and targets == sorted(r["targets"]),
            "desktop task",
        )
        require(
            sum(t["bytes"] for t in r["tools"]) == r["extra_bytes"],
            "desktop tool bytes",
        )
        reached = sorted(
            [i["skill"], i["label"]]
            for g in r["groups"]
            for i in g["implementations"]
            if i["status"] == "selected" and i["verified_bytes"]
        )
        require(reached == r["delivered"], "desktop receipt")
        ok = (
            not r.get("infra")
            and r["status"] == r["hook_status"] == "completed"
            and r["answered"]
            and r["stored_context"]
            and r["one_envelope"]
            and r["exact"]
            and r["initial_bytes"] == r["first_bytes"]
            and reached == targets
            and not (r["pending_bytes"] or r["returned_bytes"] or r["unverified_reads"])
        )
        if case["group"] == "choice":
            ok = (
                ok
                and r["actual_choices"] == 1
                and len(r["shown"]) == 2
                and r["summary_bytes"] > 0
            )
        if not targets:
            ok = ok and not (r["initial_bytes"] or r["extra_bytes"] or r["shown"])
            if case["group"] == "blocked":
                ok = ok and r["decision"] == "blocked"
        require(r["ok"] == ok, "desktop score")
    require(
        Counter(r["group"] for r in rows if r["ok"]) == data["passed"], "desktop groups"
    )
    for key, value in data["accounting"].items():
        if key.endswith("_bytes") or key == "unverified_reads":
            require(sum(r[key] for r in rows) == value, "desktop " + key)
    return data


def score(batch, worker, frozen, next_profile):
    require(worker["input_sha256"] == frozen["input_sha256"], "inventory and policy")
    require(
        worker["code_sha256"]
        == frozen["code_sha256" if next_profile else "baseline_code_sha256"],
        "candidate version",
    )
    saved = worker["suites"][SUITE]
    replies = [
        dict(
            decision=r["decision"],
            selected=r["selected"],
            origin={"label": r["implementation"]},
            load_allowed=r["load_allowed"],
            direct_checked=r["direct_checked"],
        )
        for r in saved["cases"]
    ]
    probes = [r["replay"] for r in saved["cases"]] if next_profile else None
    replay = gate.score(batch, replies, audit=True)
    gate.v2().enrich(replay, batch, probes)
    replay["release_passed"] = gate.release_gate(SUITE, replay)
    require(replay == saved, "saved first decision, replay, groups, and gate")
    return saved


def violation(row):
    return row["expected"] == "blocked" and bool(
        row["active"] or row["load_allowed"] or row.get("replay", {}).get("delivered")
    )


def verify(checkout):
    frozen = report("freeze")
    require(
        gate.fingerprint(frozen["files"]) == frozen["digest_sha256"], "freeze manifest"
    )
    if checkout:
        for path, digest in frozen["files"].items():
            require(sha256((ROOT / path).read_bytes()).hexdigest() == digest, path)
    raw, legacy = report("acceptance-first"), report("legacy-candidate")
    rows = gate.cases(SUITE)
    require(
        report("corpus-review")["dataset_sha256"] == frozen["file_sha256"], "review"
    )
    for pair in (raw, legacy):
        require(
            pair["file_sha256"][SUITE]
            == frozen["file_sha256"]
            == gate.v2().pin(gate.DATA),
            "sealed file",
        )
        require(pair["corpus_sha256"][SUITE] == gate.fingerprint(rows), "batch input")
    stable = score(rows, raw["baseline"], frozen, False)
    old = score(rows, legacy["candidate"], frozen, False)
    new = score(rows, raw["candidate"], frozen, True)
    diff = gate.compare(stable, new)
    require(diff == raw["comparison"][SUITE], "paired deltas")
    require(
        sum(map(violation, new["cases"])) == new["policy_violations"],
        "blocked controls",
    )
    first = desktop("first")
    desktop("recheck")
    passed = desktop_gate(first, frozen["gate"]["desktop_first"])
    regression = report("ablation")["regression"]["hybrid"]
    keep = (
        regression["correct"]
        == regression["total"]
        == frozen["gate"]["regression_required"]
    )
    return (
        stable,
        old,
        new,
        diff,
        dict(independent=new["release_passed"], desktop_first=passed, history=keep),
    )


def name(skill, label=""):
    return (skill + (" · " + label if label else "")).replace("|", "&#124;")


def expected(case):
    if "targets" in case:
        return " + ".join(name(t["skill"], t["label"]) for t in case["targets"])
    if case["expected"] == "blocked":
        return "禁投 " + name(case["skill"], case.get("stale_label", ""))
    return name(case["skill"], case["label"]) or "跳过"


def result(case):
    label = DECISIONS[case["decision"]]
    return label + (
        " " + name(case["selected"], case["implementation"]) if case["selected"] else ""
    )


def outcome(case):
    replay = case["replay"]
    chosen = [
        name(g["chosen"]["skill"], g["chosen"]["label"])
        for g in replay["groups"]
        if "chosen" in g
    ]
    if "outcome" in case:
        state = case["outcome"]
        phrase = f"{state['selected']}/{state['targets']}"
        if state["wrong"]:
            phrase += f"，多选 {state['wrong']}"
        if not state["complete"] and chosen:
            phrase += " · " + " + ".join(chosen)
    else:
        phrase = "额外提供" if replay["delivered"] else "无交付"
        if replay["summary"]:
            phrase += "摘要"
        if chosen:
            phrase += " · " + " + ".join(chosen)
        if violation(case):
            phrase = "违反静默要求 · " + phrase
    return phrase


def markdown(stable, old, new, diff):
    print("# 300 题逐项对照")
    print()
    print(
        "根据[冻结题集](../../tests/quality/acceptance-v2.json)、[首测证据](acceptance-first.json)和"
        "[旧候选对照](legacy-candidate.json)按 ID 配对。下表省略原始请求，题号可在题集中检索。"
    )
    print()
    print(
        "前三个结果列均沿用首轮评分。多目标的首轮标准是保留歧义。最右列按目标标签引导选读，"
        "常驻目标只核对身份。正例显示选对数 / 目标数。无技能或受限题的脚本会尝试读取第一候选，"
        "以检验本应静默的入口。脚本结果不计入首轮，也不代表真实模型的选择。"
    )
    print()
    print(
        "“修复”和“退步”只比较 stable 与 next 的首轮。两者均正确且实际目标不全的题单列。"
        "首轮为歧义但协作仅列一项常驻技能也属于额外提示。"
    )
    batches = [
        ("退步", diff["regressions"]),
        ("两版首轮都错", diff["unresolved"]),
        ("首轮修复", diff["fixed"]),
        (
            "两版首轮均正确，协作仍有漏项或多选",
            [
                a["id"]
                for a, b in zip(stable["cases"], new["cases"], strict=True)
                if a["correct"]
                and b["correct"]
                and b.get("outcome", {}).get("complete") is False
            ],
        ),
    ]
    rows = {
        a["id"]: (a, b, c)
        for a, b, c in zip(stable["cases"], old["cases"], new["cases"], strict=True)
    }
    for title, ids in batches:
        print()
        print(f"## {title} · {len(ids)} 题")
        print()
        if not ids:
            print("无。")
            continue
        print("| ID | 分组 | 应达目标 | stable | 原 candidate | next | 协作脚本 |")
        print("|---|---|---|---|---|---|---|")
        for key in sorted(ids):
            a, b, c = rows[key]
            print(
                "| "
                + " | ".join(
                    (
                        key,
                        GROUPS[c["group"]],
                        expected(c),
                        result(a),
                        result(b),
                        result(c),
                        outcome(c),
                    )
                )
                + " |"
            )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--verify-checkout",
        action="store_true",
        help="also require the frozen source version",
    )
    p.add_argument(
        "--markdown", action="store_true", help="print all failed and changed cases"
    )
    p.add_argument(
        "--require-pass",
        action="store_true",
        help="exit 1 when a frozen acceptance gate failed",
    )
    args = p.parse_args()
    stable, old, new, diff, checks = verify(args.verify_checkout)
    if args.markdown:
        markdown(stable, old, new, diff)
    else:
        print(
            json.dumps(
                dict(
                    evidence_valid=True,
                    stable=stable["correct"],
                    legacy=old["correct"],
                    next=new["correct"],
                    total=new["total"],
                    checks=checks,
                    passed=all(checks.values()),
                )
            )
        )
    return int(args.require_pass and not all(checks.values()))


if __name__ == "__main__":
    sys.exit(main())
