"""Validate a frozen snapshot report and export only the three answers for candidate entries.

This tool does not invoke the advisor or read any manual labels. The optional prior
report must describe the same inventory, upstream revisions and source decisions.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from skill_engine.governance import inventory
from skill_engine.governance.files import text


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _index(report):
    _check(report["schema"] == 1 and report["mode"] == "snapshot", "expected a snapshot report")
    entries = {r["id"]:r for r in report["skills"]}
    _check(len(entries) == len(report["skills"]) == report["summary"]["total"], "skill count mismatch")
    return entries


def _identity(row):
    upstream = row["upstream"]
    return (row["name"], row["hash"], *(upstream.get(k) for k in (
        "repo", "path", "status", "revision", "commit", "reference", "merged_into")))


def _plain(value):
    value = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", value)
    return " ".join(value.replace("**","").replace(chr(96),"").split())


def _losses(entry, asset, examples):
    checked, files = 0, {}
    for loss in examples:
        path, line = loss["path"], loss["line"]
        _check(loss["text"].strip() and type(line) is int and line >= 0, "invalid loss statement")
        _check(not path or path in asset["assets"], f'{entry["name"]} cites an unlisted file')
        if not line:
            continue
        _check(path and loss["kind"] in ("guide", "attachment"), "unexpected source locator")
        if path not in files:
            files[path] = text(asset["base"] / path).splitlines()
        _check(line <= len(files[path]), "line outside the original file")
        raw = _plain(files[path][line-1])
        if loss["kind"] == "guide":
            excerpt = loss["text"].partition("「")[2].rpartition("」")[0]
        else:
            excerpt = loss["text"].partition("（")[2].partition("、")[0].rstrip("）").rstrip("…")
        _check(excerpt and _plain(excerpt) in raw,
               f'{entry["name"]} evidence differs from {path} line {line}')
        checked += 1
    return checked


def _targets(entry, entries, successor):
    targets = []
    for t in successor["targets"]:
        peer = entries.get(t["id"])
        _check(peer and peer is not entry and t["name"] == peer["name"] and peer["hash"],
               "invalid handoff target")
        _check(peer["advice"]["retention"] not in ("archive","remove","replace","review"),
               "handoff target not retained")
        if successor["status"] == "conditional":
            old, new = entry["upstream"], peer["upstream"]
            _check(old["status"] == "merged" and new["status"] in ("moved","matched")
                   and old["repo"].lower() == new["repo"].lower() and old["revision"] == new["revision"]
                   and old["merged_into"] == new["path"]
                   and "/".join(filter(None,(new["path"],t["reference"]))) == old["reference"],
                   "replacement points to a different version or reference")
        if successor["status"] == "duplicate":
            _check(peer["hash"] == entry["hash"], "different package labeled as duplicate")
        targets.append(dict(name=t["name"],reference=t["reference"]))
    _check(successor["status"] in ("conditional","joint","duplicate","partial","none","retained"),
           "unknown successor status")
    _check(bool(targets) == (successor["status"] not in ("none","retained")), "invalid successor count")
    return targets


def _transfer(asset, report):
    if not report:
        return None
    kinds = ("identical","changed","missing","unknown")
    files = [p for k in kinds for p in report[k]]
    _check(not report.get("truncated") and len(files) == report["total"]
           and Counter(files) == Counter(p for p in asset["assets"] if p != "SKILL.md"),
           "attachment transfer is incomplete")
    return {k:report[k] for k in ("reference_status","total",*kinds)}


def audit(scan, snapshot, previous=None):
    entries = _index(scan)
    assets = {r["id"]:r for r in inventory.collect(snapshot, snapshot=True)["skills"]}
    _check(assets.keys() == entries.keys(), "wrong snapshot")
    earlier = _index(previous) if previous else {}
    if previous:
        _check(earlier.keys() == entries.keys(), "prior report has different IDs")
    rows, changes, lines = [], 0, 0
    for uid, r in entries.items():
        asset = assets[uid]
        _check(asset["hash"] and (asset["hash"],asset["name"]) == (r["hash"],r["name"]),
               "incomplete or changed snapshot")
        if previous:
            _check(_identity(r) == _identity(earlier[uid]), "baseline has different files or upstream evidence")
        before = earlier[uid]["advice"] if previous else {}
        a, u = r["advice"], r["upstream"]
        q = a.get("assessment")
        _check(q and q["why"].strip() and q["successor"]["answer"].strip() and q["losses"],
               f'{r["name"]} lacks an answer')
        s = q["successor"]
        targets = _targets(r,entries,s)
        if q["intent"] not in ("archive","replace","remove","optional","combine") or a["ignored"]:
            continue
        if q["intent"] == "archive":
            _check(u.get("commit") and u.get("prior_tree_equal") and not r["protected"]
                   and u["status"] == "removed" and not a["ready"], "unsupported archive recommendation")
            if len(asset["assets"]) > 1:
                _check(q["asset_review"] and a["retention"]=="review", "unreviewed attachment")
        if q["intent"] == "replace":
            _check(s["status"] == "conditional" and u.get("material_transfer") and
                   not r["instructed"] and (not r["protected"] or a["group_only"] and not a["ready"]),
                   "unchecked replacement")
        if q["intent"] == "remove":
            _check(s["status"] == "duplicate" and not asset["deployments"] and not r["protected"],
                   "unverified removal")
        lines += _losses(r,asset,q["losses"])
        changes += int(previous is not None and any(a[k] != before[k] for k in ("action","retention")))
        rows.append(dict(name=r["name"], action=a["action"], retention=a["retention"],
                         before=before.get("action",""), before_retention=before.get("retention",""),
                         intent=q["intent"], why=q["why"], asset_review=q["asset_review"],
                         successor=dict(status=s["status"], answer=s["answer"], targets=targets),
                         losses=[{k:l[k] for k in ("kind","text","path","line")} for l in q["losses"]],
                         group_only=a["group_only"], ready=a["ready"], repo=u["repo"],
                         commit=u.get("commit",""), reference=u.get("reference",""),
                         transfer=_transfer(asset,u.get("material_transfer"))))
    summary = scan["summary"]["simplification"]
    _check(len(rows) == summary["total"] and Counter(r["intent"] for r in rows) == summary["intents"]
           and sum(r["asset_review"] for r in rows) == summary["asset_review"]
           and Counter(r["successor"]["status"] for r in rows) == summary["successors"],
           "summary and individual assessments disagree")
    return dict(schema=1, total=len(assets), answered=len(entries), checked_lines=lines,
                changed=changes if previous else None, rows=rows)


def render(result, template=None):
    if template is None:
        template = Path(__file__).with_name("simplification_review.html").read_text(encoding="utf-8")
    _check(template.count("__REVIEW_DATA__") == 1, "invalid report template")
    data = json.dumps(result,ensure_ascii=False,separators=(",",":"))
    return template.replace("__REVIEW_DATA__", data.replace("<","\\u003c").replace(">","\\u003e")
                            .replace("&","\\u0026"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scan",type=Path,required=True)
    parser.add_argument("--snapshot",type=Path,required=True)
    parser.add_argument("--previous",type=Path)
    parser.add_argument("--html",action="store_true")
    args = parser.parse_args()
    result = audit(json.loads(args.scan.read_text(encoding="utf-8")),args.snapshot,
                   json.loads(args.previous.read_text(encoding="utf-8")) if args.previous else None)
    print(render(result) if args.html else json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
