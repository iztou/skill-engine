"""Score already-frozen governance outputs against independent, operator-supplied records.

Run from the project root via python -B -m tools.compare_governance. This is
acceptance tooling, deliberately excluded from both the CLI and runtime builds.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from skill_engine.governance.files import database, github


def check(condition, message):
    if not condition:
        raise ValueError(message)


def frozen(path):
    raw = path.read_bytes()
    result = json.loads(raw)
    check(result["schema"] == 1 and result["analysis_version"] == "1.4", "unexpected input version")
    result["digest"] = sha256(raw).hexdigest()
    return result


def registration(root):
    with database(root / "skills-manager.db") as db:
        rows = {r["id"]: dict(r) for r in db.execute(
            "SELECT id,name,source_type,source_ref,source_ref_resolved,source_subpath,source_revision FROM skills")}
        targets = Counter(tuple(r) for r in db.execute(
            "SELECT skill_id,tool,target_path,mode,status FROM skill_targets"))
    check({x[0] for x in targets}.issubset(rows), "orphaned target")
    return rows, targets


def assets(report, stage):
    entries = {s["id"]: s for s in report["skills"]}
    check(len(entries) == len(report["skills"]) and entries.keys() == stage[0].keys(), "different skill IDs")
    check(all(r["name"] == stage[0][uid]["name"] and r["source_type"] == stage[0][uid]["source_type"]
              for uid, r in entries.items()), "asset identity discrepancy")
    targets = Counter((r["id"], d["agent"], d["path"], d["mode"], d["recorded"])
                      for r in entries.values() for d in r["deployments"])
    check(targets == stage[1], "deployment discrepancy")
    check(report["summary"]["paths"] == len({t[2] for t in targets}), "physical path mismatch")
    check(report["summary"]["total"] == len(entries) and report["summary"]["deployments"] == sum(targets.values())
          and report["summary"]["git"] == sum(r["source_type"] == "git" for r in entries.values()),
          "registration counts changed")
    return entries


def groups(path, *, stop=""):
    result = {}
    section = ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            section = line[3:].split("（")[0]
            if stop and section == stop:
                break
        elif match := re.match(r"^\| (?:`([^`]+)`|\[([^\]]+)\]\([^)]*\)) \| (.*) \|$", line):
            name = match[1] or match[2]
            check(name not in result, "duplicate manual label: " + name)
            result[name] = (section, match[3])
    return result


def cited_sources(path):
    rows = {}
    label = ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            label = line[3:].split("（")[0]
        if match := re.match(r"^\| ([^| ]+) \| (?:import|local|git) \| (.+?) \| (.+?) \| ", line):
            name, repo, target = match.groups()
            def value(s):
                return s.split("]")[0].lstrip("[") if s != "—" else ""
            rows[name] = (label, value(repo), value(target).removesuffix("SKILL.md").rstrip("/"))
    return rows


def pair_indices(report):
    names = {s["id"]: s["name"] for s in report["skills"]}
    return {tuple(sorted((names[p["left"]], names[p["right"]]))): p for p in report["relations"]}


def pair_scores(report, pairs):
    index = pair_indices(report)
    def grade(key):
        p = index.get(key, {})
        return dict(names=key, kind=p.get("kind", "unreported"), together=p.get("review_together", False),
                    combination=p.get("combination", False), evidence=p.get("review_reasons", [])[:2])
    keys = [tuple(sorted(p)) for p in pairs]
    results = [grade(k) for k in keys]
    return dict(pairs=results, related=sum(r["kind"] != "unreported" for r in results),
                together=sum(r["together"] for r in results), combine=sum(r["combination"] for r in results),
                extra_review=[k for k, p in index.items() if p["review_together"] and k not in keys],
                extra_combine=[k for k, p in index.items() if p["combination"] and k not in keys])


def manual_data(base, names):
    early = groups(base / "local-review/README.md", stop="宿主管理")
    git = base / "git-skills-review/README.md"
    updated = groups(git)
    records = base / "upstream-review"
    origins = cited_sources(records / "README.md")
    results = groups(records / "RESTORED.md")
    retired = groups(records / "RETIRED-28.md")
    check(set(early) == set(origins) == set(results) == names, "incomplete manual baseline")
    check(set(retired) == {n for n, v in results.items() if v[0] == "原路径失效"}, "retired label mismatch")
    initial_pairs = []
    for name, (section, comment) in early.items():
        if section == "合并":
            related = [n for n in names if n != name and re.search(
                r"(?<![\w-])" + re.escape(n) + r"(?![\w-])", comment, flags=re.ASCII)]
            check(len(related) == 1, f"missing or ambiguous initial pair for {name}")
            initial_pairs.append((name, related[0]))
    later_pairs = re.findall(r"^- ([\w.-]+) \+ ([\w.-]+)｜", git.read_text(encoding="utf-8"), re.M)
    check(len(initial_pairs) == len(later_pairs) == 7, "unexpected number of groups")
    return early, updated, origins, results, retired, initial_pairs, later_pairs


def target(item):
    return (github(item["source_ref_resolved"]) or github(item["source_ref"])).lower(), item["source_subpath"] or ""


def destination(row):
    u = row["upstream"]
    return u["repo"].lower(), u["path"]


def proposal(row):
    return (row["upstream"]["status"], *destination(row), row["advice"]["action"],
            row["advice"]["retention"], row["protected"], row.get("required_by", []))


def tally(rows, recovered, final, removed):
    suggested = {uid for uid, s in rows.items() if s["advice"]["action"] in {"replace","archive","remove"}}
    restores = {uid for uid, s in rows.items() if s["advice"]["action"] == "restore"}
    exact = {uid for uid in recovered & restores if destination(rows[uid]) == target(final[uid])}
    names = lambda ids: sorted(rows[i]["name"] for i in ids)
    return dict(recovered=len(recovered), restore_proposals=len(restores), matched=len(exact),
                restore_missed=names(recovered-exact), extra_restores=names(restores-recovered),
                retired=len(removed), flagged=len(suggested), common=len(suggested & removed),
                extra=names(suggested-removed), missed=names(removed-suggested),
                agreement=len(rows)-len(suggested ^ removed),
                revisions=names({uid for uid in exact if rows[uid]["upstream"]["revision"] != final[uid]["source_revision"]}))


def score(args):
    # Never call the analyzer from the comparator. Load outputs before reading labels.
    scan, current = frozen(args.scan), frozen(args.current)
    first = frozen(args.first) if args.first else None
    replay = frozen(args.replay) if args.replay else None
    check(scan["mode"] == "snapshot" and current["mode"] == "live", "wrong report mode")
    stages = [registration(p) for p in args.stages]
    original, bound, consolidated, before_final, final = (s[0] for s in stages)
    initial, live = assets(scan, stages[0]), assets(current, stages[-1])
    check(set(original) == set(bound) >= set(consolidated) >= set(before_final) >= set(final),
          "unexpected additions or ID changes")
    early, latest, sources, outcomes, retired, early_pairs, later_pairs = manual_data(
        args.manual, {r["name"] for r in original.values()})
    check({s["name"] for s in final.values() if s["source_type"] == "git"} == set(latest), "Git skill list changed")
    recovered = {k for k in final if original[k]["source_type"] != "git" and final[k]["source_type"] == "git"}
    removed = original.keys()-final.keys()
    phase = [dict(skills=len(rows), git=sum(v["source_type"] == "git" for v in rows.values()),
                  deployments=sum(targets.values()), paths=len({d[2] for d in targets})) for rows,targets in stages]
    metrics = tally(initial, recovered, final, removed)
    records, inferred = [], Counter()
    for uid, row in initial.items():
        name, up, rec = row["name"], row["upstream"], row["advice"]
        group, repo, folder = sources[name]
        human, note = outcomes[name]
        candidates = [*row["candidates"],up,*up.get("history",[])]
        matching = [c for c in candidates if repo and c.get("repo","").lower() == repo.lower()]
        if matching:
            inferred[group] += 1
        if repo and folder:
            inferred["manual_paths"] += 1
            inferred["path_matches"] += int(any(c.get("path") == folder for c in matching))
        if human.startswith("已并入"):
            check(uid not in consolidated and uid in bound, "unexpected consolidation timing")
            inferred["reference_matches"] += int(up.get("reference","").endswith("/"+note))
        if name in retired:
            expected = "moved" if "换源" in retired[name][0] else "removed"
            inferred["retired_history_matches"] += int(up["status"] == expected)
        if uid in recovered:
            decision = "restore" if bound[uid]["source_type"] == "git" else "move"
        elif uid in removed:
            decision = "merge" if uid not in consolidated else "remove" if name in retired else "registration"
        else:
            decision = "retain"
        found = uid in removed
        flagged = rec["action"] in {"replace","archive","remove"}
        # Deliberate allowlist: no installation paths, prose from guides, skill IDs, user notes or prompts.
        records.append(dict(
            name=name, early=early[name][0], current_label=latest.get(name, ("",))[0],
            manual=decision, phase=human, action=rec["action"], retention=rec["retention"],
            same_retirement=found == flagged, status=up["status"], evidence_kind=group,
            candidate=repo, repo=up.get("repo",""), path=up.get("path",""), confidence=up["confidence"],
            source_match=(destination(row) == target(final[uid]) if uid in recovered else None),
            source_clues=[c["kind"] for c in row["candidates"]],
            extra_paths=[c["path"] for c in up.get("history",[]) if c.get("status")=="matched"],
            old_path=folder, rev=up.get("revision",""), bound_rev=final.get(uid,{}).get("source_revision") or "",
            commit=up.get("commit") or next((q["commit"] for q in up.get("history",[]) if "commit" in q),""),
            ref=up.get("reference",""), tree_equal=up.get("tree_equal"), guide_equal=up.get("guide_equal"),
            prior_equal=up.get("prior_equal"), historical=up.get("historical_guide"), description_only=up.get("description_only"),
            prior_tree=up.get("prior_tree_equal"), prior_changes=len(up.get("prior_differences",[])),
            reason=up.get("removal_reason",""), dependencies=len(row["requires"]), used_by=row["required_by"],
            protected=row["protected"], instructed=row["instructed"], scripts=row["counts"]["scripts"],
            rules=sum(p.startswith("rules/") for p in row["assets"]),
            optional=rec["optional_entry"], host_count=len(up.get("host_requirements",[])),
            absent_files=len(up.get("missing_assets",[])), changed_files=len(up.get("changed_assets",[])),
            added_files=len(up.get("added_assets",[])), permission_changes=len(up.get("mode_changes",[])),
            files=row["counts"]["files"], agents=row["impact"]["agents"], paths=row["impact"]["paths"],
            fingerprint=row["hash"], group_only=rec["group_only"], ready=rec["ready"],
            local_external=sum(d["kind"]=="external" for d in row["requires"]),
            current_external=sum(d["kind"]=="external" for d in live.get(uid,{}).get("requires",[])),
            current_action=live.get(uid,{}).get("advice",{}).get("action",""),
            current_optional=live.get(uid,{}).get("advice",{}).get("optional_entry",False),
            current_codex=live.get(uid,{}).get("codex","")))
    result = dict(schema=1, phases=phase, metrics=metrics, evidence=dict(inferred),
                  initial_pairs=pair_scores(scan,early_pairs), later_pairs_on_backup=pair_scores(scan,later_pairs),
                  later_pairs=pair_scores(current,later_pairs), scan=scan["summary"], current=current["summary"],
                  inputs=scan["inputs"], digests={"scan":scan["digest"],"current":current["digest"]}, rows=records)
    result["applications_now"] = [{k: app[k] for k in ("provider","name","version")}
                                  for app in current.get("applications",[])]
    if first:
        entries = assets(first,stages[0])
        result["first_pass"] = dict(metrics=tally(entries, recovered, final, removed), summary=first["summary"],
                                    early=pair_scores(first,early_pairs), later=pair_scores(first,later_pairs))
        result["digests"]["first"] = first["digest"]
    if replay:
        entries = assets(replay,stages[0])
        result["replay"] = dict(
            different_decisions=[r["name"] for uid,r in initial.items() if proposal(r)!=proposal(entries[uid])],
            different_revisions=[r["name"] for uid,r in initial.items()
                                 if r["upstream"]["revision"] != entries[uid]["upstream"]["revision"]],
            same_relations=scan["relations"]==replay["relations"],same_summary=scan["summary"]==replay["summary"])
        result["digests"]["replay"] = replay["digest"]
    result["git_priorities"] = {}
    for label, value in (("保留","keep"),("按需","on_demand")):
        subset = [r for r in records if r["current_label"]==label]
        result["git_priorities"][label] = dict(total=len(subset), same=sum(r["current_action"]==value for r in subset),
                                              actions=dict(Counter(r["current_action"] for r in subset)))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scan",type=Path,required=True)
    parser.add_argument("--current",type=Path,required=True)
    parser.add_argument("--first",type=Path)
    parser.add_argument("--replay",type=Path)
    parser.add_argument("--manual",type=Path,default=Path("reports"))
    parser.add_argument("--html",action="store_true",help="emit a self-contained, read-only comparison")
    parser.add_argument("--stages",type=Path,nargs=5,required=True,
                        metavar=("ORIGINAL","BOUND","CONSOLIDATED","BEFORE_FINAL","LIVE"))
    args = parser.parse_args()
    result = score(args)
    if args.html:
        template = Path(__file__).with_name("governance_review.html").read_text(encoding="utf-8")
        data = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        print(template.replace("__REVIEW_DATA__", data.replace("<", "\\u003c").replace(">", "\\u003e")
                               .replace("&", "\\u0026")))
    else:
        print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
