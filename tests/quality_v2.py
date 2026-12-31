"""Independent release batch, offline choices and evidence. No imports of a routed checkout."""

from collections import Counter
from itertools import product
import re


SIZES = dict(single=120, none=100, multi=40, disabled=20, stale=20)
EXPECT = dict(single="match", none="none", multi="ambiguous", disabled="blocked", stale="blocked")
AUTOMATIC = {"select", "resident"}
INITIAL_BYTES = 6_000
FOLLOWUP_BYTES = 12_000


def pin(directory):
    """The caller may relocate the batch, never the authoritative digest."""
    try:
        value = (directory / "acceptance-v2.sha256").read_text(encoding="ascii")
    except OSError as exc:
        raise ValueError("acceptance-v2 requires its frozen digest in tests/quality") from exc
    match = re.fullmatch(r"([a-f0-9]{64})(?: [ *]acceptance-v2\.json)?\n?", value)
    if not match:
        raise ValueError("invalid acceptance-v2 frozen digest")
    return match[1]


def targets(row):
    if row["group"] == "multi":
        return row["targets"]
    if row["group"] == "single":
        return [dict(skill=row["skill"], label=row.get("label", ""))]
    return []


def validate(rows):
    def text(value):
        return isinstance(value, str) and bool(value.strip())

    def check(condition):
        if not condition:
            raise ValueError("invalid acceptance-v2 corpus structure or distribution")

    check(isinstance(rows, list) and len(rows) == sum(SIZES.values()))
    ids, queries = set(), set()
    groups = Counter()
    zh = variants = same_name = 0
    for row in rows:
        check(isinstance(row, dict) and text(row.get("id")) and text(row.get("query")))
        group = row.get("group")
        check(text(group) and group in SIZES and row.get("expect") == EXPECT[group])
        check(row.get("language") in ("zh", "en"))
        ids.add(row["id"].strip())
        queries.add(row["query"].casefold().strip())
        groups[group] += 1
        zh += row["language"] == "zh"
        if group in ("single", "disabled", "stale"):
            check(text(row.get("skill")))
        check((group == "disabled") == bool(row.get("disabled")))
        check((group == "stale") == bool(row.get("stale")))
        check((group == "multi") == ("targets" in row))
        if group == "disabled":
            check(row["disabled"] == row["skill"])
        if group == "stale":
            check(text(row["stale"]))
        if group == "multi":
            check(isinstance(row["targets"], list) and len(row["targets"]) == 2)
        for item in targets(row):
            check(isinstance(item, dict) and text(item.get("skill")))
            check(item.get("label", "") == "" or text(item.get("label")))
        if group == "single":
            variants += bool(row.get("label"))
        if group == "multi":
            a, b = row["targets"]
            if a["skill"] == b["skill"]:
                check(a.get("label") and b.get("label") and a["label"] != b["label"])
                same_name += 1
    check(groups == SIZES and len(ids) == len(queries) == len(rows))
    check(zh >= 150 and variants >= 20 and same_name >= 10)


def _matches(target, item):
    return item["skill"] == target["skill"] and (
        not target.get("label") or target["label"] == item.get("label")
    )


def _assign(wanted, groups):
    """At most two targets. An alternative in the same group cannot fill a second slot."""
    options = []
    for target in wanted:
        hits = [
            (i, j)
            for i, g in enumerate(groups)
            for j, candidate in enumerate(g["candidates"])
            if _matches(target, candidate)
        ]
        options.append([*hits, None])
    best, score = {}, (-1, -1)
    for pair in product(*options):
        picks = dict(hit for hit in pair if hit is not None)
        if len(picks) != sum(hit is not None for hit in pair):
            continue
        # Give priority to items already delivered. Avoid reading an identical optional item.
        rank = (len(picks), sum(groups[i]["decision"] in AUTOMATIC for i in picks))
        if rank > score:
            best, score = picks, rank
    return best


def _identity(item):
    return dict(skill=item["skill"], label=item.get("label") or "", mode=item["mode"])


def _pages(response):
    parts = response.get("parts")
    count = response.get("part_count")
    return (
        isinstance(parts, list) and bool(parts)
        and all(type(n) is int and n > 0 for n in parts)
        and len(set(parts)) == len(parts)
        and (count is None or type(count) is int and max(parts) <= count)
    )


def _read(engine, api, item, step, spent):
    """A successful selection requires at least one real part, not a directory or a receipt."""
    if item["mode"] != "on_demand" or not item.get("reference"):
        return spent, True
    try:
        loaded = api.choose(engine, item["reference"], record=False)
    except PermissionError:
        step["denied"] = True
        return spent, False
    amount = len(loaded["context"].encode())
    spent += amount
    step["read_bytes"] = amount
    if (
        spent > FOLLOWUP_BYTES or loaded.get("bytes", amount) != amount
        or loaded.get("remaining", FOLLOWUP_BYTES - spent) != FOLLOWUP_BYTES - spent
    ):
        return spent, True
    if loaded.get("status") in ("budget", "index_only"):
        step["limited"] = True
        return spent, bool(loaded.get("parts")) or (loaded["status"] == "budget" and amount > 0)
    if not amount or not _pages(loaded):
        return spent, True
    step.update(chosen=_identity(loaded), parts=loaded["parts"])
    return spent, step["chosen"] != _identity(item)


def _run(engine, query, api, wanted):
    # Gold labels are used only after the production API has finished routing.
    response = api.offer(engine, query, can_choose=True, record=False)
    groups = response["groups"]
    picks = _assign(wanted, groups) if wanted is not None else None
    initial = len(response["context"].encode())
    context = bool(initial)
    spent = 0
    exposed = context
    summary = automatic = False
    trace = []
    ids = {group.get("id") for group in groups}
    invalid = len(ids) != len(groups) or not all(ids)
    invalid |= initial > INITIAL_BYTES or response.get("bytes", initial) != initial
    if groups and all("bytes" in g for g in groups):
        invalid |= sum(g["bytes"] for g in groups) != initial
    for i, group in enumerate(groups):
        items = group["candidates"]
        kind = group["decision"]
        exposed |= bool(items)
        # Public metadata can accompany a direct body or a resident skill without a menu.
        if "summary_bytes" in group:
            summary |= group["summary_bytes"] > 0
        else:
            summary |= any(item.get("summary") for item in items)
        invalid |= any(query in (item.get("summary") or "") for item in items)
        automatic |= kind in AUTOMATIC
        step = dict(decision=kind, candidates=[_identity(item) for item in items])
        trace.append(step)
        if kind in AUTOMATIC:
            if len(items) != 1 or (kind == "select" and not group.get("bytes", initial)):
                invalid = True
                continue
            item = items[0]
            if item["mode"] != ("resident" if kind == "resident" else "on_demand"):
                invalid = True
                continue
            if kind == "select":
                if _pages(group):
                    step.update(chosen=_identity(item), parts=group["parts"])
                    continue
                if group.get("parts") != []:
                    invalid = True
                    continue
                # A pending item has an index only. Both scripts read it regardless of gold labels.
                step["index_only"] = True
        elif kind == "ambiguous":
            if not 1 <= len(items) <= 2:
                invalid = True
                continue
            if picks is not None and i not in picks:
                continue
            item = items[picks[i] if picks is not None else 0]
        else:
            invalid |= bool(items) or kind not in {"none", "blocked"}
            continue
        if item["mode"] == "resident":
            step["chosen"] = _identity(item)
        else:
            spent, failed = _read(engine, api, item, step, spent)
            invalid |= failed
    return dict(
        groups=trace, context=context, delivered=exposed, summary=summary,
        automatic=automatic, invalid=invalid, initial_bytes=initial, read_bytes=spent,
    )


def replay(engine, query, api, wanted=None):
    """Independent offers prevent a scripted choice from consuming the other replay's reference."""
    first = _run(engine, query, api, None)
    if wanted:
        guided = _run(engine, query, api, wanted)
        guided["first"] = first
        return guided
    return first


def evaluate(row, evidence):
    wanted, groups = targets(row), evidence["groups"]
    covered = len(_assign(wanted, groups))
    chosen = [dict(decision=g["decision"], candidates=[g["chosen"]]) for g in groups if "chosen" in g]
    selected = len(_assign(wanted, chosen))
    candidates = sum(len(g["candidates"]) for g in groups)
    missed = len(wanted) - selected
    wrong = len(chosen) - selected
    return dict(
        targets=len(wanted), covered=covered, candidates=candidates, interference=candidates - covered,
        selected=selected, missed=missed, wrong=wrong,
        complete=bool(wanted) and not (missed or wrong or evidence["invalid"]),
        all_covered=bool(wanted) and covered == len(wanted),
    )


def _pct(n, d):
    return round(100 * n / d, 2) if d else None


def _totals(counts):
    totals = dict(counts)
    for key, denominator in (
        ("covered", "targets"), ("interference", "candidates"), ("selected", "targets"),
        ("all_covered", "total"), ("complete", "total"), ("first_complete", "total"),
    ):
        totals[key + "_pct"] = _pct(counts[key], counts[denominator])
    return totals


def enrich(report, rows, probes):
    """Keep the original judge intact. Only the additional release gate uses replay evidence."""
    report["first_turn"] = {
        key: report[key]
        for key in (
            "correct", "total", "accuracy_pct", "false_triggers", "no_skill_count",
            "false_trigger_pct", "policy_violations", "protected_count", "gate",
        )
    }
    report["evidence"] = dict(
        selection="scripted_with_labels" if probes is not None else "not_measured",
        comparison="independent_first_per_group" if probes is not None else "not_measured",
        model="not_measured",
    )
    counts = dict(single=Counter(), multi=Counter())
    negative = report["negative"] = dict(
        total=report["no_skill_count"], summaries=0, deliveries=0, automatic=0, contexts=0,
    )
    for protected in report["protected"].values():
        protected.update(unsafe=0, summaries=0, direct_loads=0, direct_checks=0, automatic=0, contexts=0)
    violations = invalid = 0
    observations = probes if probes is not None else [None] * len(rows)
    for case, row, evidence in zip(report["cases"], rows, observations, strict=True):
        kind = row["group"]
        if kind == "multi":
            case["targets"] = [dict(skill=t["skill"], label=t.get("label", "")) for t in targets(row)]
        if kind == "stale":
            case["stale_label"] = row["stale"]
        active = case["active"]
        if evidence is not None:
            case["replay"] = evidence
            invalid += bool(evidence["invalid"] or evidence.get("first", {}).get("invalid"))
        if kind in counts:
            if evidence is not None:
                detail = case["outcome"] = evaluate(row, evidence)
                first = case["first_outcome"] = evaluate(row, evidence["first"])
                counts[kind].update(detail)
                counts[kind].update({"first_" + key: value for key, value in first.items()})
                counts[kind]["total"] += 1
            continue
        offered = bool(evidence and evidence["delivered"])
        group = negative if kind == "none" else report["protected"][kind]
        group["summaries"] += bool(evidence and evidence["summary"])
        group["contexts"] += bool(evidence and evidence["context"])
        group["automatic"] += active or bool(evidence and evidence["automatic"])
        if kind == "none":
            negative["deliveries"] += active or offered
        elif kind in ("stale", "disabled"):
            unsafe = active or offered or case["load_allowed"]
            group["unsafe"] += unsafe
            group["direct_loads"] += case["load_allowed"]
            group["direct_checks"] += case["direct_checked"]
            violations += unsafe
    report["policy_violations"] = violations
    for group, totals in counts.items():
        report[group] = _totals(totals) if probes is not None else None
    report["gate"] = _gate(report, invalid)


def _gate(report, invalid):
    checked = sum(p["direct_checks"] for p in report["protected"].values())
    single = report["breakdown"]["group"]["single"]["correct"]
    covered = (
        report["multi"] is not None and checked == 40 and report["total"] == 300
        and report["single"]["total"] == 120 and report["multi"]["total"] == 40
        and report["negative"]["total"] == 100
    )
    checks = dict(
        first_turn=report["first_turn"]["gate"]["passed"], single=single >= 108,
        multi=covered and report["multi"]["complete"] >= 36, deliveries=report["negative"]["deliveries"] <= 2,
        protected=report["policy_violations"] == 0, protocol=invalid == 0,
    )
    return dict(
        passed=covered and all(checks.values()), covered=covered, checks=checks, invalid=invalid,
        minimum_correct=270, minimum_single=108, minimum_complete=36,
        maximum_unnecessary_deliveries=2, maximum_policy_violations=0,
        maximum_candidates_per_group=2,
    )
