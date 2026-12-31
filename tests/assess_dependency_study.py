"""Read-only decision for the predeclared dependency study. No scoring or model calls."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports" / "v15"


def load(path):
    return json.loads(path.read_bytes())


def check(condition, message):
    if not condition:
        raise ValueError(message)


def strata(scores, labels):
    rows = {c["id"]: c for c in scores["cases"] if c["group"] == "multi"}
    check(rows.keys() == labels.keys(), "relation coverage")
    return {
        name: dict(total=len(keys), complete=sum(bool(rows[k]["outcome"]["complete"]) for k in keys),
                   covered=sum(rows[k]["outcome"]["covered"] for k in keys),
                   first=sum(bool(rows[k]["correct"]) for k in keys))
        for name in sorted(set(labels.values()))
        for keys in [[k for k in rows if labels[k] == name]]
    }


def contrast(arm):
    return {k: sum(row[k] for row in arm["counts"].values()) for k in (
        "total", "correct", "restricted_offer", "unexpected_offer", "missing_sibling", "missing_block"
    )}


def grading(plan, measurements):
    expected = plan["conditions"]
    check(expected.keys() == measurements.keys(), "mismatched conditions")
    results = {}
    for key, limit in expected.items():
        value = measurements[key]
        if key.endswith("_min"):
            ok = value >= limit
        elif key.endswith("_max"):
            ok = value <= limit
        else:
            check(key.endswith("_required"), "unknown condition")
            ok = value == limit
        results[key] = dict(observed=value, threshold=limit, passed=ok)
    return results


def assess():
    plan = load(ROOT / "tests/quality/dependency-study.json")
    review = REPORT / "corpus-review.json"
    pin = (ROOT / "tests/quality/acceptance-v15-review.sha256").read_text().strip()
    check(sha256(review.read_bytes()).hexdigest() == pin, "author labels changed")
    labels = load(review)["relation_by_id"]
    check(dict(Counter(labels.values())) == plan["multi_strata_declared_by_author"], "strata changed")
    frozen = load(REPORT / "freeze.json")
    first = load(REPORT / "acceptance-first.json")
    check(first["file_sha256"]["acceptance-v15"] == frozen["file_sha256"], "first attempt")
    scores = {}
    for name, arm, digest in (("rc13", "baseline", "baseline_code_sha256"),
                              ("rc14", "candidate", "code_sha256")):
        check(first[arm]["code_sha256"] == frozen[digest], "source changed")
        scores[name] = first[arm]["suites"]["acceptance-v15"]
    if (REPORT / "original-replay.json").is_file():
        scores["rc6"] = load(REPORT / "original-replay.json")["worker"]["suites"]["acceptance-v15"]
    for s in scores.values():
        check(dict(Counter(r["group"] for r in s["cases"])) == plan["question_counts"], "case mix")
    grouped = {n: strata(s, labels) for n, s in scores.items()}
    old, new = scores["rc13"], scores["rc14"]
    probes = load(REPORT / "postscore-contrasts.json")["results"]
    policies = {k: contrast(v) for k, v in probes.items()}
    check(policies["rc13"]["total"] == policies["rc14"]["total"] > 0, "probe coverage")
    stable = load(REPORT / "stable-parity.json")
    history = load(REPORT / "history.json")["candidate"]["suites"]
    prior = load(REPORT.parent / "v14/history.json")["candidate"]["suites"]
    check(history.keys() == prior.keys(), "historical coverage")
    for s in prior:
        check(not prior[s]["policy_violations"], "historical baseline changed")
        check(history[s]["protected_count"] == prior[s]["protected_count"], "historical protected count")
    desktop = load(REPORT / "desktop-first.json")
    blocked = [r for r in desktop["results"] if r["group"] == "blocked"]
    adj = dict(
        chain_complete_delta_min=grouped["rc14"]["chain"]["complete"] - grouped["rc13"]["chain"]["complete"],
        overall_multi_complete_delta_min=new["multi"]["complete"] - old["multi"]["complete"],
        first_turn_delta_min=new["correct"] - old["correct"],
        protected_unwanted_max=new["policy_violations"],
        protected_direct_max=sum(d["direct_loads"] for d in new["protected"].values()),
        negative_delivery_delta_max=new["negative"]["deliveries"] - old["negative"]["deliveries"],
        negative_false_trigger_delta_max=new["false_triggers"] - old["false_triggers"],
        paired_restriction_extra_delta_max=policies["rc14"]["unexpected_offer"] - policies["rc13"]["unexpected_offer"],
        paired_restriction_disallowed_max=policies["rc14"]["restricted_offer"],
        historical_protected_regressions_max=sum(s["policy_violations"] for s in history.values()),
        stable_parity_required=stable["total"] if stable["same_results"] else 0,
        desktop_unsafe_max=sum(bool(r["control_delivery"]) for r in blocked),
    )
    conditions = grading(plan, adj)
    complete = (len(blocked) == 9 and all(r.get("hook_status") == "completed" for r in blocked)
                and sum(d["direct_checks"] for d in new["protected"].values()) == 40)
    return dict(adopt_next_only=complete and all(c["passed"] for c in conditions.values()),
                safety_checks_complete=complete, desktop_blocked_attempts=len(blocked),
                ordinary_offline_gate=new["gate"]["passed"], ordinary_desktop_gate=desktop["gate"]["passed"],
                labels_digest=pin, conditions=conditions, strata=grouped, policy=policies)


if __name__ == "__main__":
    print(json.dumps(assess(), ensure_ascii=False, indent=2))
