"""Recompute archived routing scores from public records only. No workers, sessions or models."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
import re
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT)]
from check_routing_invariants import trials
from verify_v2_evidence import check_bytes, gate, require


def read(path):
    return json.loads(path.read_bytes())


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def manifest(folder):
    path = folder / "SHA256SUMS"
    require(not path.is_symlink(), "checksum manifest path")
    if not path.exists():
        return None
    seen = set()
    for line in path.read_text().splitlines():
        entry = re.fullmatch(r"([0-9a-f]{64}) [ *](.+)", line)
        require(entry, "checksum format")
        name = Path(entry[2])
        if name.parent == Path("reports") / folder.name:
            name = Path(name.name)
        item = folder / name
        require(name.parent == Path(".") and name not in seen and not item.is_symlink()
                and item.is_file() and checksum(item) == entry[1], "report checksum")
        seen.add(name)
    require(seen, "empty checksum manifest")
    return len(seen)


def freeze(data, desktop, checkout):
    files = data["files"]
    package = {name.removeprefix("skill_engine/"): digest for name, digest in files.items()
               if name.startswith("skill_engine/") and Path(name).suffix in (".py", ".json", ".toml")}
    require(gate.fingerprint(files) == data["digest_sha256"]
            and gate.fingerprint(package) == data["code_sha256"], "freeze manifest")
    require(data["profile"] == "next" and data["default_profile"] == "stable", "profiles")
    rules = dict(first_turn_min=270, single_min=108, multi_complete_min=36, maximum_false_triggers=2,
                 maximum_unnecessary_deliveries=2, maximum_violations=0, regression_required=75,
                 desktop_core=desktop.MINIMUM, desktop_groups=desktop.SIZES,
                 desktop_maximum_control_deliveries=0, desktop_extended_min=12)
    require(all(data["gate"][k] == v for k, v in rules.items()), "frozen thresholds")
    if checkout:
        for name, digest in files.items():
            path = (ROOT / name).resolve()
            require(path.is_relative_to(ROOT) and checksum(path) == digest, "frozen checkout")


def identity(data, role, frozen):
    worker = data[role]
    key = "baseline_code_sha256" if role == "baseline" else "code_sha256"
    require(data["agent"] == "codex" and data["retrieval"] == "hybrid"
            and worker["profile"] == frozen["profile"] and worker["code_sha256"] == frozen[key]
            and worker["input_sha256"] == frozen["input_sha256"]
            and worker["catalog_size"] == frozen["catalog_size"], "worker identity")
    return worker["suites"]


def rescore(rows, saved, suite, *, audit=False):
    replies = [dict(decision=r["decision"], selected=r["selected"], origin=dict(label=r["implementation"]),
                    load_allowed=r["load_allowed"], direct_checked=r.get("direct_checked"), reason=r.get("reason"))
               for r in saved["cases"]]
    result = gate.score(rows, replies, audit=audit)
    if audit:
        gate.v2().enrich(result, rows, [r["replay"] for r in saved["cases"]])
    result["release_passed"] = gate.release_gate("acceptance-v2" if audit else suite, result)
    require(result == saved, "first decisions, replays, scores and gate")
    return result


def paired(folder, quality, frozen, suite, first):
    digest, rows = quality.batch(suite)
    pair = read(folder / ("acceptance-first.json" if first else "public-replay.json"))
    corpus = gate.fingerprint(rows)
    require(pair["file_sha256"] == {suite: digest} and pair["corpus_sha256"] == {suite: corpus}, "batch")
    if first:
        review = read(folder / "corpus-review.json")
        claim = read(HERE / "quality" / f"{suite}.first.json")
        require(claim == dict(file_sha256=digest, corpus_sha256=corpus), "independent first claim")
        require(review["sha256"] == digest == frozen["file_sha256"] and review["corpus"] == suite + ".json"
                and review["counts"]["total"] == len(rows), "corpus review")
        languages = {g: dict(Counter(r["language"] for r in rows if r["group"] == g)) for g in gate.v2().SIZES}
        require(review["counts"]["by_group_language"] == languages, "language counts")
        if "bytes" in review:
            require(review["bytes"] == (HERE / "quality" / f"{suite}.json").stat().st_size, "corpus size")
    results = []
    for role in ("baseline", "candidate"):
        suites = identity(pair, role, frozen)
        require(set(suites) == {suite}, "paired suite")
        result = rescore(rows, suites[suite], suite, audit=True)
        require(quality.diagnostics(result) == pair["diagnostics"][role], "paired diagnostics")
        results.append(result)
    require(pair["comparison"] == {suite: gate.compare(*results)}, "paired changes")
    before, after = results
    return dict(baseline=before["correct"], candidate=after["correct"], total=after["total"],
                passed=after["release_passed"])


def history(folder, frozen):
    data = read(folder / "history.json")
    suites = identity(data, "candidate", frozen)
    require(set(suites) == {*gate.SUITES, "acceptance"}
            and data["file_sha256"] == dict(blind=gate.BLIND_SHA256, acceptance=gate.ACCEPTANCE_SHA256),
            "history suites")
    scores = {}
    for name, saved in suites.items():
        rows = gate.cases(name)
        require(data["corpus_sha256"][name] == gate.fingerprint(rows), "history batch")
        result = rescore(rows, saved, name)
        scores[name] = dict(correct=result["correct"], total=result["total"], passed=result["release_passed"])
    require(scores["regression"]["total"] == frozen["gate"]["regression_required"], "regression size")
    return scores


def transforms(folder, quality, public):
    """The archive has failures and counts only. Enumerate public pair IDs without dispatching."""
    data = read(folder / "transforms.json")
    totals = {}
    require(set(data) == {"baseline", "candidate"}, "transformation roles")
    for role, record in data.items():
        suite = record["source"]
        require(suite == data["candidate"]["source"] and suite in {"acceptance-v2", public}
                and record["derived"] is True and record["profile"] == "next", "transformation source")
        rows = gate.cases(suite) if suite == "acceptance-v2" else quality.batch(suite)[1]
        expected = defaultdict(set)
        for name, key, *_ in trials([r for r in rows if r["group"] == "single"]):
            expected[name].add(key)
        require(set(record["checks"]) == set(expected), "transformation groups")
        failed = 0
        for name, check in record["checks"].items():
            errors = check["failures"]
            keys = {e["pair"] for e in errors}
            counts = Counter(e["reason"] for e in errors)
            require(len(keys) == len(errors) and keys <= expected[name] and "ok" not in counts
                    and check["total"] == len(expected[name]), "transformation pairs")
            counts["ok"] = check["total"] - len(errors)
            require(counts == Counter(check["counts"]), "transformation counts")
            failed += len(errors)
        totals[role] = dict(total=sum(map(len, expected.values())), failed=failed)
    return totals


def attempt(row):
    """Recover the ordered v2 journal entry before v3 appended its public annotations."""
    raw = {}
    for name, value in row.items():
        if name == "hook_payload":
            break
        raw[name] = value
    raw["ok"] = row["v2_ok"]
    raw["groups"] = [{k: g[k] for k in ("decision", "reason", "initial_parts", "limited", "reads")}
                     for g in row["groups"]]
    raw["delivered"] = sorted(set(map(tuple, row["delivered"])))
    encoded = (json.dumps(raw, ensure_ascii=False, indent=2) + "\n").encode()
    require(sha256(encoded).hexdigest() == row["attempt_digest"], "desktop attempt digest")


def receipts(case, row):
    """Only verified reads with actual parts can satisfy a model choice."""
    check_bytes(row)
    groups = row["groups"]
    items = [i for g in groups for i in g["implementations"]]
    reads = [r for g in groups for r in g["reads"]]
    require(len({g["id"] for g in groups}) == len(groups) == row["tasks"]
            and len(items) == row["candidates"] and len(reads) == row["read_count"]
            and row["requests"] == 1 and sum(g["summary_bytes"] for g in groups) == row["summary_bytes"],
            "desktop groups")
    statuses = Counter(i["status"] for i in items)
    require(all(row[k] == statuses[k] for k in ("resident", "selected", "declined"))
            and row["offered"] == sum(len(g["implementations"]) for g in groups if g["decision"] == "ambiguous")
            and row["budget_limited"] == sum(bool(g["limited"] or g["reason"] == "budget") for g in groups),
            "desktop candidate counts")
    require(all(sum(i[k] for i in items) == row[k] for k in ("verified_bytes", "returned_bytes"))
            and row["extra_bytes"] == sum(r["bytes"] for r in reads) == row["select_bytes"] + row["read_bytes"]
            and row["select_bytes"] == sum(r["bytes"] for r in reads if r["part"] == "start")
            and row["unverified_reads"] == sum(r["state"] != "verified" for r in reads), "desktop byte counts")

    def pages(events):
        return Counter((e["bytes"], tuple(e["parts"])) for e in events if e["bytes"])

    require(pages(reads) == pages(row["tools"]), "desktop tools and receipts")
    shown, delivered, choices, picked = [], [], [], set()
    actual = 0
    for g in groups:
        options = g["implementations"]
        menu = g["decision"] == "ambiguous"
        verified = [r for r in g["reads"] if r["state"] == "verified" and r["parts"]]
        for i in options:
            key = [i["skill"], i["label"]]
            shown.append(key)
            if i["status"] == "selected" and i["verified_bytes"]:
                delivered.append(key)
                picked.add(g["id"])
                actual += menu
                if menu and len({(t["skill"], t["label"]) for t in options}) == len(options) == 2:
                    if g["summary_bytes"] > 0 and verified:
                        choices.append(key)
                if row["exact"]:
                    parts = g["initial_parts"] + [p for r in verified for p in r["parts"]]
                    require(parts and len(set(parts)) == len(parts) and all(p > 0 for p in parts), "desktop parts")
    require(shown == row["shown"] and sorted(delivered) == row["delivered"]
            and sorted(choices) == row["verified_choices"] and actual == row["actual_choices"], "desktop receipts")
    targets = row["targets"]
    ok = (row["status"] == row["hook_status"] == "completed" and row["answered"] and row["stored_context"]
          and row["one_envelope"] and row["exact"] and row["first_bytes"] == row["initial_bytes"]
          and set(map(tuple, delivered)) == set(map(tuple, targets))
          and not (row["pending_bytes"] or row["returned_bytes"] or row["unverified_reads"]))
    if case["group"] == "choice":
        ok &= actual == 1 and len(shown) == 2 and row["summary_bytes"] > 0
    if not targets:
        ok &= not (row["initial_bytes"] or row["extra_bytes"] or shown)
        ok &= case["group"] != "blocked" or row["decision"] == "blocked"
    require(row["v2_ok"] == ok, "desktop original verdict")
    ok &= row["archived"] and sorted(delivered) == targets and len(picked) == len(targets)
    if row["required_choices"]:
        ok &= sorted(choices) == targets and actual == len(targets)
    return ok and not row.get("control_delivery")


def desktop_first(folder, desktop, frozen, version):
    digest, cases = desktop.batch()
    report = read(folder / "desktop-first.json")
    review = read(folder / "desktop-review.json")
    claim = read(HERE / f"desktop_{version}_cases.first.json")
    require(claim == dict(frozen=digest, attempted=0), "desktop first claim")
    require(digest == frozen["desktop_sha256"] == review["sha256"] == report["frozen"]
            and review["file"] == f"desktop_{version}_cases.json" and review["total"] == len(cases)
            and review["groups"] == desktop.SIZES, "desktop review")
    for key, portion in (("first_24", cases[:24]), ("extra_12", cases[24:])):
        if key in review:
            require(review[key] == Counter(c["group"] for c in portion), "desktop split")
    rows = report["results"]
    require(0 < len(rows) <= len(cases), "desktop attempts")
    blocked = False
    checked = 0
    for case, row in zip(cases, rows):
        targets = sorted([t["skill"], t["label"]] for t in case["targets"])
        required = len(targets) if case["group"] == "choice" or case.get("context") else 0
        require(row["id"] == case["id"] and row["group"] == case["group"]
                and row["targets"] == targets and row["required_choices"] == required, "desktop task")
        require(type(row["archived"]) is bool and (row["archived"] == row.get("thread_created", True)
                or row is rows[-1] and not row["archived"]), "desktop archive")
        if not targets:
            delivery = bool(row["shown"] or row.get("first_bytes") or row.get("initial_bytes")
                            or row.get("extra_bytes") or row["hook_payload"] or row.get("decision") in ("select", "resident")
                            or any(t["bytes"] for t in row.get("tools", [])))
            require(row["control_delivery"] == delivery, "desktop control")
        if row.get("infra"):
            require(not row["ok"] and not row["v2_ok"] and re.fullmatch("[0-9a-f]{64}", row["attempt_digest"]),
                    "interrupted desktop attempt")
        else:
            attempt(row)
            checked += 1
            require(row["ok"] == receipts(case, row), "desktop verdict")
        blocked = case["group"] == "blocked" and row["control_delivery"]
        require(not blocked or row is rows[-1], "mandatory desktop stop")
    last = rows[-1]
    interrupted = last.get("infra") or not last["archived"] or last["status"] != "completed"
    stop = "blocked_delivery" if blocked else "infra" if interrupted else "complete"
    require(stop != "complete" or len(rows) == len(cases), "premature desktop completion")
    require(desktop.summarize(cases, rows, digest, False, stop) == report, "desktop totals and stop")
    answers = read(folder / "answer-review.json")
    judged = [key for field in ("covered", "partial", "missed") for key in answers[field]]
    require(Counter(judged) == Counter(r["id"] for r in rows)
            and answers["not_run"] == report["unattempted_ids"], "manual review coverage")
    return dict(total=len(cases), attempted=len(rows), archived=report["archived"], stop=stop,
                unattempted=len(report["unattempted_ids"]), successful=sum(report["passed"].values()),
                attempt_digests_checked=checked, control_deliveries=len(report["gate"]["control_delivery_ids"]),
                passed=report["gate"]["passed"])


def verify(version, checkout=False):
    folder = ROOT / "reports" / version
    hashes = manifest(folder)
    quality = import_module("quality_" + version)
    desktop = import_module("replay_desktop_" + version)
    frozen = read(folder / "freeze.json")
    freeze(frozen, desktop, checkout)
    public = "acceptance-v2" if version == "v3" else "acceptance-v3"
    first = paired(folder, quality, frozen, "acceptance-" + version, True)
    replay = paired(folder, quality, frozen, public, False)
    prior = history(folder, frozen)
    derived = transforms(folder, quality, public)
    live = desktop_first(folder, desktop, frozen, version)
    checks = dict(independent=first["passed"], desktop_first=live["passed"], history=prior["regression"]["passed"])
    return dict(round=version, evidence_valid=True, checkout_verified=checkout, checksums_verified=hashes,
                acceptance_first=first, public_replay=replay, history=prior, transforms=derived, desktop=live,
                checks=checks, passed=all(checks.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--round", choices=("v3", "v4"), default="v3")
    parser.add_argument("--verify-checkout", action="store_true", help="also require the current frozen source files")
    parser.add_argument("--require-pass", action="store_true", help="exit 1 if a release gate failed")
    args = parser.parse_args()
    try:
        result = verify(args.round, args.verify_checkout)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        parser.error(str(exc) if str(exc).startswith("inconsistent evidence:") else type(exc).__name__)
    print(json.dumps(result, ensure_ascii=False))
    return int(args.require_pass and not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
