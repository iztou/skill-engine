"""Replay the two frozen paired reports with the original judge. No engine or service required."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

import quality_eval as gate

SNAPSHOT = gate.DATA / "paired-v1.json"
# All label pairs below use the same order as LANGUAGES.
LANGUAGES = ("en", "zh-CN")
SUITES = {
    "blind": ("Initial suite rerun", "首批题复测"),
    "acceptance": ("First independent acceptance run", "独立验收首测"),
}
PROFILES = {"baseline": "stable", "candidate": "candidate"}
GROUPS = {
    "task": ("General tasks", "一般任务"),
    "variant": ("Multiple implementations", "多实现"),
    "none": ("No skill needed", "无需技能"),
    "negated": ("Negation", "否定"),
    "multi": ("Multiple intents", "多意图"),
    "disabled": ("Disabled skill", "禁用"),
    "stale": ("Stale source", "来源过期"),
}


def score_pair(data, suite):
    rows = gate.cases(suite)
    replies = data[suite]
    if len(replies) != len(rows) or set(replies) != {r["id"] for r in rows}:
        raise ValueError("wrong or missing frozen IDs")
    old, new = [gate.score(rows, (replies[r["id"]][p] for r in rows)) for p in PROFILES.values()]
    return old, new, gate.compare(old, new)


def public_reply(case):
    reply = {"decision": case["decision"], "reason": case["reason"]}
    if case["selected"]:
        reply["selected"] = case["selected"]
    if case["implementation"]:
        reply["origin"] = {"label": case["implementation"]}
    if case["load_allowed"]:
        reply["load_allowed"] = True
    return reply


def archive(paired, acceptance, frozen):
    """Extract just the diagnostics needed to replay the scores, then verify the round trip."""
    base = paired["baseline"]
    # Compare the catalog size across runs, but keep it out of public exports.
    data = dict(code_sha256=base["code_sha256"], frozen=frozen)
    for key in ("dev", "regression"):
        data[key] = dict(total=base["suites"][key]["total"])
        for role, profile in PROFILES.items():
            summary = paired[role]["suites"][key]
            if summary["total"] != data[key]["total"]:
                raise ValueError("different suite sizes")
            data[key][profile] = summary["correct"]
    for suite, doc in (("blind", paired), ("acceptance", acceptance)):
        if doc["corpus_sha256"][suite] != gate.fingerprint(gate.cases(suite)):
            raise ValueError("different frozen corpus")
        replies = data[suite] = {}
        for role, profile in PROFILES.items():
            run = doc[role]
            if (
                run["profile"] != profile
                or doc["retrieval"] != "hybrid"
                or any(run[k] != base[k] for k in ("input_sha256", "code_sha256", "catalog_size"))
            ):
                raise ValueError("incompatible paired runs")
            for case in run["suites"][suite]["cases"]:
                pair = replies.setdefault(case["id"], {})
                if profile in pair:
                    raise ValueError("duplicate ID")
                pair[profile] = public_reply(case)
        old, new, diff = score_pair(data, suite)
        # Reports omit document bodies. Never publish a replay if that loses a trigger or policy violation.
        for role, scored in zip(PROFILES, (old, new), strict=True):
            original = doc[role]["suites"][suite]
            if any(original[k] != v for k, v in scored.items() if k != "cases"):
                raise ValueError("lossy diagnostic replay")
        if diff != doc["comparison"][suite]:
            raise ValueError("paired differences changed")
    return data


def failure(case):
    """Return an English/Chinese label pair so both reports use the same classification."""
    want, got = case["expected"], case["decision"]
    active = got in gate.SELECTIONS or bool(case["selected"])
    if want == "blocked":
        if active or case["load_allowed"]:
            return ("Policy violation", "策略违规")
        return ("Incorrect block status", "拦截状态错误")
    if got == "blocked":
        return ("False block", "误拦截")
    if want == "none":
        return ("False trigger", "误触发") if active else ("Unnecessary clarification", "多余澄清")
    if want == "ambiguous":
        return ("Selected without clarification", "未澄清即选中") if active else ("Missed clarification", "漏澄清")
    if got == "ambiguous":
        return ("Unnecessary clarification", "多余澄清")
    if got == "none":
        if case["reason"] == "formatting":
            return ("False block by formatting rule", "格式规则误拦截")
        return ("Missed selection", "漏选")
    return ("Wrong skill", "选错技能") if case["skill"] != case["selected"] else ("Wrong implementation", "选错实现")


def outcome(row, expected=False):
    keys = ("expected", "skill", "label") if expected else ("decision", "selected", "implementation")
    value = " ".join(row[k] for k in keys if row[k])
    if not expected and row["load_allowed"]:
        value += " (load allowed)"
    return f"`{value}`"


def describe(suite, old, new, diff, *, lang):
    column = LANGUAGES.index(lang)
    zh = lang == "zh-CN"
    failures = [r for r in new["cases"] if not r["correct"]]
    prior = {r["id"]: r for r in old["cases"]}
    link = f"[{suite}-v1.json](tests/quality/{suite}-v1.json)"
    fixed, regressed, unresolved = (len(diff[k]) for k in ("fixed", "regressions", "unresolved"))
    yield f"## {SUITES[suite][column]}"
    if zh:
        yield f"按 ID 查阅 {link}。相对 stable 修复 {fixed} 题，退步 {regressed} 题，双方均错 {unresolved} 题。"
        header = "| 题组 | stable 正确 | candidate 正确 | 候选失败分布 |"
    else:
        yield (
            f"Look up each ID in {link}. Compared with stable, the candidate fixed {fixed} cases "
            f"and regressed on {regressed}. Both policies missed {unresolved} cases."
        )
        header = "| Group | Correct (stable) | Correct (candidate) | Candidate errors |"
    yield header + "\n| --- | ---: | ---: | --- |"
    for group, labels in GROUPS.items():
        a, b = [rep["breakdown"]["group"][group] for rep in (old, new)]
        counts = Counter(failure(r) for r in failures if r["group"] == group)
        sep, empty = ("、", "无") if zh else (", ", "None")
        types = sep.join(
            f"{label[column]} {n}" if zh else f"{label[column]} ({n})" for label, n in counts.most_common()
        ) or empty
        yield f"| {labels[column]} | {a['correct']}/{a['total']} | {b['correct']}/{b['total']} | {types} |"
    if zh:
        yield f"### 候选失败 {len(failures)} 题"
        header = "| ID | 题组 | 预期 | stable 实际 | candidate 实际 | 候选原因码 | 失误 | 对比 |"
    else:
        yield f"### Candidate errors ({len(failures)} cases)"
        header = "| ID | Group | Expected | Stable | Candidate | Candidate reason | Error | Comparison |"
    yield header + "\n| --- | --- | --- | --- | --- | --- | --- | --- |"
    for r in failures:
        key = r["id"]
        change = ("**Regression**", "**退步**") if prior[key]["correct"] else ("Both missed", "均错")
        yield (
            f"| {key} | {GROUPS[r['group']][column]} | {outcome(r, True)} | {outcome(prior[key])} | "
            f"{outcome(r)} | `{r['reason']}` | {failure(r)[column]} | {change[column]} |"
        )


def markdown(data, *, lang="en"):
    column = LANGUAGES.index(lang)
    zh = lang == "zh-CN"
    pairs = {suite: score_pair(data, suite) for suite in SUITES}
    if zh:
        yield "# 路由候选策略冻结结果"
        yield "[English](QUALITY_RESULTS.md) · **简体中文** · [技术文档](README.zh-CN.md#技术文档)"
        yield (
            "**两组均未通过，默认保持 `stable`。** 首批题复测的误触发率超标。"
            "独立验收首测的准确率和误触发率均未达标。两组分别判定，不能合并计分。"
        )
        yield (
            "2026-12-29，两次运行对同一份技能清单使用混合检索。"
            "首批题此前已公开，历史首次成绩见 [验收说明](QUALITY.zh-CN.md)。独立验收题在候选冻结后首次运行。"
            "后续变更不得覆盖这次结果，两组公开题只用于回归。"
        )
        yield (
            "下表根据当时保存的决策按题号复算。公开题库已将部分题目改为虚构场景，并统一替换了相关技能标识。"
            "新题面未参与这次历史测量。详见[公开题库说明](QUALITY.zh-CN.md#公开题库与历史成绩)。"
        )
        header = "| 题集 | 策略 | 正确率 ≥ 90% | 误触发率 < 3% | 策略违规须为 0 | 结论 |"
    else:
        yield "# Frozen results for the candidate routing policy"
        yield "**English** · [简体中文](QUALITY_RESULTS.zh-CN.md) · [Documentation](README.md#documentation)"
        yield (
            "**The candidate failed both suites. The default remains `stable`.** "
            "False triggers exceeded the limit on the initial rerun. The first independent acceptance run "
            "missed both the accuracy and false-trigger targets. Each suite must pass separately."
        )
        yield (
            "Both runs used hybrid retrieval and the same catalog on December 29, 2026. "
            "The initial suite was already public. See the [evaluation guide](QUALITY.md) for its first scores. "
            "The independent suite ran for the first time after the candidate was frozen. "
            "Keep these results intact and use both public suites only for regression testing."
        )
        yield (
            "The table scores saved decisions by case ID. The public edition uses fictional scenarios and "
            "a substitute skill ID for selected cases. The historical runs used the original prompts. "
            "See [public cases and historical scores](QUALITY.md#public-cases-and-historical-scores)."
        )
        header = "| Suite | Policy | Accuracy ≥ 90% | False triggers < 3% | Policy violations = 0 | Result |"
    yield header + "\n| --- | --- | ---: | ---: | ---: | --- |"
    for suite, (old, new, _) in pairs.items():
        for profile, rep in zip(PROFILES.values(), (old, new), strict=True):
            status = ("Pass", "通过") if rep["gate"]["passed"] else ("Fail", "未通过")
            left, right = ("（", "）") if zh else (" (", ")")
            yield (
                f"| {SUITES[suite][column]} | {profile} | {rep['correct']}/{rep['total']}{left}{rep['accuracy_pct']:.2f}%{right}"
                f" | {rep['false_triggers']}/{rep['no_skill_count']}{left}{rep['false_trigger_pct']:.2f}%{right}"
                f" | {rep['policy_violations']}/{rep['protected_count']} | {status[column]} |"
            )
    dev, reg = data["dev"], data["regression"]
    if zh:
        yield (
            f"开发题只作诊断，stable 与 candidate 分别答对 {dev['stable']}/{dev['total']} 和 "
            f"{dev['candidate']}/{dev['total']}。历史回归分别答对 {reg['stable']}/{reg['total']} 和 "
            f"{reg['candidate']}/{reg['total']}，要求全对。"
        )
        yield (
            "首批题至少需答对 216 题，候选刚好达到。第二批至少需答对 202 题，候选还差 12 题。"
            "每组最多允许 1 次误触发。分母为所有预期 `none` 的题，包含部分否定题。"
            "多余澄清只扣准确率。`match` 要求技能名和指定实现均正确。`formatting` 误拦截指格式规则返回 "
            "`none`，两组均无错误的 `blocked` 决策。原因码来自路由器，表示触发分支。"
        )
        yield (
            "预期 `blocked` 时，选中任何技能、返回正文或允许直接读取均算策略违规。"
            "冻结时的 stable 在独立验收中两次误选其他常驻技能，A102-en 误选 `deep-research`，"
            "A110-en 误选 `vitepress`。两次均未交付受限正文，直接读取均被拒绝。"
            "候选在这两题都返回 `blocked`。B120-en 和 A111-zh 返回 `ambiguous`，只扣准确率。"
            "公开后对 stable 的保护性修补单列于 [回归记录](QUALITY.zh-CN.md#公开后仅对-stable-做的保护性修补回归)。"
        )
    else:
        yield (
            f"The development suite is diagnostic only. Stable scored {dev['stable']}/{dev['total']} "
            f"and the candidate scored {dev['candidate']}/{dev['total']}. The historical regression suite "
            f"requires a perfect score. Stable scored {reg['stable']}/{reg['total']} and the candidate "
            f"scored {reg['candidate']}/{reg['total']}."
        )
        yield (
            "The candidate met the first suite’s minimum of 216 correct answers. It fell 12 short of the "
            "second suite’s minimum of 202. Each suite allows at most one false trigger. The denominator "
            "counts every case expecting `none`, including some negated requests. Unnecessary clarification "
            "only affects accuracy. A `match` requires the right skill and any specified implementation. "
            "A false block by `formatting` means that a formatting rule returned `none`. Neither suite had "
            "an incorrect `blocked` decision. The router’s reason codes identify the branch that fired."
        )
        yield (
            "When a case expects `blocked`, selecting any skill, returning its body or allowing a direct read "
            "counts as a policy violation. In the independent suite the frozen stable policy incorrectly selected "
            "two other resident skills, `deep-research` for A102-en and `vitepress` for A110-en. Both requests "
            "received no restricted text and direct reads were denied. The candidate returned `blocked` for both. "
            "Its `ambiguous` responses to B120-en and A111-zh affected only accuracy. "
            "See the [separate regression record](QUALITY.md#stable-policy-fixes-after-publication) "
            "for subsequent fixes to stable."
        )
    for suite, results in pairs.items():
        yield from describe(suite, *results, lang=lang)
    if zh:
        yield "## 复核依据"
        yield (
            "在仓库根目录运行 `python3 -B tests/quality_failures.py --lang zh-CN | cmp - QUALITY_RESULTS.zh-CN.md`。"
            "脚本用 [配对快照](tests/quality/paired-v1.json) 和原评判器重新计分，"
            "无需读取用户目录。重新调用路由器的步骤见 [复现说明](QUALITY.zh-CN.md)。"
        )
        yield f"冻结时评测器记录的代码 SHA-256 为 `{data['code_sha256']}`。下表为冻结时的检索和规则文件。"
        yield "| 文件 | SHA-256 |\n| --- | --- |"
    else:
        yield "## Verify the results"
        yield (
            "Run `python3 -B tests/quality_failures.py | cmp - QUALITY_RESULTS.md` from the repository root. "
            "The script applies the original scoring rules to the [paired snapshot](tests/quality/paired-v1.json) "
            "without reading your home directory. The [evaluation guide](QUALITY.md) also explains how to run "
            "the router on your own library."
        )
        yield (
            f"The evaluator recorded `{data['code_sha256']}` as the code SHA-256 at the time of the freeze. "
            "The table lists the frozen retrieval and rule files."
        )
        yield "| File | SHA-256 |\n| --- | --- |"
    for path, digest in data["frozen"].items():
        yield f"| `{path}` | `{digest}` |"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--archive",
        nargs=3,
        type=Path,
        metavar=("PAIRED", "ACCEPTANCE", "MANIFEST"),
        help="export a sanitized paired JSON snapshot from original reports instead of Markdown",
    )
    parser.add_argument("--lang", choices=LANGUAGES, default="en", help="Markdown language (default: en)")
    args = parser.parse_args()
    if args.archive:
        paired, acceptance, manifest = args.archive
        frozen = {}
        for line in manifest.read_text().splitlines():
            digest, name = line.split()
            if not re.fullmatch(r"[0-9a-f]{64}", digest) or not re.fullmatch(
                r"skill_engine/(?:rules/)?[\w.-]+\.(?:py|json)", name
            ):
                parser.error("invalid frozen file entry")
            frozen[name] = digest
        data = archive(json.loads(paired.read_bytes()), json.loads(acceptance.read_bytes()), frozen)
        # Keep each pair on one line for review by ID.
        print("{")
        for key, value in data.items():
            if key not in SUITES:
                print(f'  "{key}": {json.dumps(value, ensure_ascii=False)},')
                continue
            print(f'  "{key}": {{')
            print(",\n".join(f'    "{k}": {json.dumps(v, ensure_ascii=False)}' for k, v in value.items()))
            print("  }," if key == "blind" else "  }")
        print("}")
        return
    previous_table = False
    for block in markdown(json.loads(SNAPSHOT.read_bytes()), lang=args.lang):
        if not (previous_table and block.startswith("|")) and not block.startswith("# "):
            print()
        print(block)
        previous_table = block.startswith("|")


if __name__ == "__main__":
    main()
