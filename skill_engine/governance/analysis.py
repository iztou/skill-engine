"""Opt-in analysis pipeline shared by the console and the CLI. No routing or command execution."""
from collections import Counter
import json
import os
from pathlib import Path
import re
import sqlite3

from ..observations import TRAFFIC
from . import advisor, assessment, dependencies, inventory, overlap, provenance, upstream
from .files import database, github, text


def _usage(workspace, warnings):
    if not workspace:
        return None
    try:
        with database(Path(workspace).expanduser() / "events.sqlite") as db:
            hits = db.execute("""
                SELECT skill, count(*), sum(coalesce(f.critical,0)),
                       sum(case when f.feedback='correct' then 1 else 0 end),
                       sum(case when f.feedback in ('wrong','should_skip') then 1 else 0 end)
                FROM events e LEFT JOIN event_flags f ON f.event_id=e.id
                WHERE decision IN ('select','resident') AND (""" + TRAFFIC["normal"] + """)
                GROUP BY skill""")
            return {name: dict(selections=n, critical=c, positive=p, negative=m) for name, n, c, p, m in hits}
    except (OSError, ValueError, sqlite3.Error):
        warnings.append("无法读取现有使用记录，未新建工作区或对使用量作推断。")
        return None


def _preferences(path, rows, warnings):
    if not path:
        return {}
    prefs = json.loads(text(Path(path).expanduser(), 2 * 1024 * 1024))
    if (not isinstance(prefs, dict) or type(prefs.get("schema")) is not int or prefs["schema"] != 1
            or not isinstance(prefs.get("decisions"), dict)):
        raise ValueError("需要版本 1 的偏好文件")
    hashes = {r["id"]: r["hash"] for r in rows}
    accepted = {}
    for uid, entry in prefs["decisions"].items():
        if (not isinstance(entry, dict) or entry.get("value") not in ("keep", "ignore")
                or not isinstance(entry.get("hash"), str) or not re.fullmatch("[0-9a-f]{64}", entry["hash"])):
            raise ValueError("偏好仅支持有效的内容指纹和 keep 或 ignore")
        if hashes.get(uid) == entry["hash"]:
            accepted[uid] = entry["value"]
    skipped = len(prefs["decisions"]) - len(accepted)
    if skipped:
        warnings.append(f"已跳过 {skipped} 个指纹过期或不属于本次扫描的偏好。")
    return accepted


def _directives(home, project, inputs, *, default_profile):
    paths = [Path(p).expanduser() for p in inputs]
    if home:
        codex = Path(home) / ".codex"
        if default_profile and os.environ.get("CODEX_HOME"):
            codex = Path(os.environ["CODEX_HOME"]).expanduser()
        if codex.resolve() == codex:
            paths.extend(p for p in (codex / "AGENTS.md", Path(home) / "AGENTS.md") if p.is_file())
    if project:
        for root in (project, *project.parents):
            if root == Path.home() or root == root.parent:
                break
            if (root / "AGENTS.md").is_file():
                paths.append(root / "AGENTS.md")
            if (root / ".git").exists():
                break
    return [text(p) for p in dict.fromkeys(paths)]


def _compare(rows, deps, semantic, warnings):
    usable = sum(row["readable"] for row in rows)
    if usable > 512:
        warnings.append("超过 512 个可读入口，本次跳过两两比较，未排除重复。")
        return [], 0
    # Verified identity can supply the family signal. Do not mutate the recorded binding.
    subjects = []
    for r in rows:
        source = r["upstream"]
        family = r["repo"]
        if source["status"] in ("matched", "moved"):
            family = source["repo"]
        elif len(r["candidates"]) == 1 and r["candidates"][0]["kind"] in ("lock", "checkout", "bound"):
            family = r["candidates"][0]["repo"]
        subjects.append(dict(r, repo=family.casefold()))
    return overlap.analyze(subjects, deps, semantic=semantic, warnings=warnings), usable * (usable-1) // 2


def _health(row):
    u = row["upstream"]
    if u["status"] != "unknown":
        return u["status"]
    if row["source_type"] == "git":
        if row["last_check_failed"]:
            return "check_failed"
        if row["remote_revision"] and row["revision"] and row["remote_revision"] != row["revision"]:
            return "revision_differs"
        return "unchecked" if row["repo"] else "unsupported"
    return "candidate" if row["candidates"] else "unbound"


def analyze(home, *, snapshot=False, evidence_home=None, project=None, locks=(), instructions=(),
            preferences=None, workspace=None, semantic=None, repositories=None, online=False,
            search_github=False, progress=None):
    """A snapshot sees its own library only. Extra provenance must be supplied explicitly."""
    if snapshot and (project or workspace):
        raise ValueError("历史备份不能混入当前项目或工作区使用数据")
    if search_github and not online:
        raise ValueError("公开名称检索需同时显式启用 --online 和 --search-github")
    progress = progress or (lambda message: None)
    project = Path(project).expanduser().resolve(strict=True) if project else None
    progress("正在统计中央库、共享部署和文件指纹")
    report = inventory.collect(home, snapshot=snapshot, project=project)
    rows, warnings, summary = report["skills"], report["warnings"], report["summary"]
    choices = _preferences(preferences, rows, warnings)
    usage = _usage(workspace, warnings)
    default_profile = not snapshot and not evidence_home and report["mode"] != "directory"
    if default_profile:
        evidence_home = Path.home()
    if evidence_home:
        evidence_home = Path(evidence_home).expanduser().resolve(strict=True)
    if snapshot and (evidence_home or locks or instructions):
        warnings.append("安装记录、插件清单和指令只作为外部线索，可能晚于备份。未引入实时部署或使用数据。")
    directives = _directives(evidence_home, project, instructions, default_profile=default_profile)
    progress("正在核对安装锁、同步记录和仓库线索")
    options = provenance.candidates(rows, evidence_home=evidence_home, locks=locks, warnings=warnings)
    for row in rows:
        row["candidates"] = options[row["id"]]
    search = (lambda row: provenance.search_missing(row, warnings)) if search_github else None
    verified = upstream.verify(rows, repositories or {}, online=online, progress=progress, search=search)
    for row in rows:
        uid = row["id"]
        result = verified[uid]
        result["confidence"] = provenance.confidence(options[uid], result)
        if result.get("discovered") and not options[uid] and result["status"] == "matched":
            options[uid].append(dict(repo=result["repo"], path=result["path"], branch=result.get("branch", ""),
                                     revision=result["revision"], kind="tree", evidence=result["evidence"][0]))
        row.update(upstream=result, preference=choices.get(uid, ""), usage=(
            usage.get(row["name"], dict(selections=0, critical=0, positive=0, negative=0)) if usage is not None else None))
        row["source_health"] = _health(row)
    progress("正在提取技能引用、脚本和外部依赖")
    deps = dependencies.analyze(rows, instructions=directives)
    for row in rows:
        if row.get("composition_role"):
            deps[row["id"]]["protected"] = True
    progress("正在逐对比较目录、正文、能力和条件冲突")
    relations, pairs = _compare(rows, deps, semantic, warnings)
    for row in rows:
        data = deps[row["id"]]
        row.update(data, warnings=[*row["warnings"], *data["warnings"]])
        row["impact"] = dict(agents=len(row["agents"]), paths=len({d["path"] for d in row["deployments"]}),
                             required_by=len(row["required_by"]))
    progress("正在生成精简建议和证据清单")
    proposals = advisor.recommend(rows, relations)
    for row in rows:
        row["advice"] = proposals[row["id"]]
        for key in ("base", "guide", "sync", "blobs"):
            row.pop(key)
    summary.update(
        unbound=len(rows)-summary["git"], fingerprints=sum(bool(r["hash"]) for r in rows),
        locked=sum(any(o["kind"] == "lock" for o in r["candidates"]) for r in rows),
        upstream=dict(Counter(r["upstream"]["status"] for r in rows)),
        health=dict(Counter(r["source_health"] for r in rows)),
        actions=dict(Counter(r["advice"]["action"] for r in rows if not r["advice"]["ignored"])),
        simplification=assessment.summary(proposals),
        ignored=sum(r["advice"]["ignored"] for r in rows), protected=sum(r["protected"] for r in rows),
        optional_entries=sum(r["advice"]["optional_entry"] for r in rows),
        dependencies=sum(len(r["requires"]) for r in rows), pairs=pairs,
        related=len(relations), independent=pairs-len(relations),
        relationships=dict(Counter(r["kind"] for r in relations)),
        review_together=sum(r["review_together"] for r in relations),
        combinations=sum(r["combination"] for r in relations))
    if usage is not None:
        warnings.append("仅统计本工作区按名称记录的正常选择和反馈。无记录不代表没有使用。")
    if not online and not repositories:
        warnings.append("本次未连接 GitHub 或本地 Git 仓库，安装线索不代表上游仍然有效。")
    return dict(report, schema=1, analysis_version="1.4", relations=relations,
                inputs=dict(online=online, search_github=search_github, profile=bool(evidence_home),
                            locks=len(locks), instructions=len(directives),
                            repositories=len(repositories or {}), semantic=semantic is not None, usage=usage is not None))


def command(args):
    repositories = {}
    for pair in args.repo:
        slug, sep, path = pair.partition("=")
        if (not sep or not path or not slug or github(slug) != slug or slug.lower() in repositories):
            raise ValueError("--repo expects unique OWNER/REPO=DIR entries")
        repositories[slug.lower()] = Path(path).expanduser().resolve(strict=True)
    semantic = None
    if args.model:
        from ..semantic import SemanticIndex
        semantic = SemanticIndex(args.model.expanduser())
    return analyze(args.snapshot or args.home or Path.home() / ".skills-manager", snapshot=bool(args.snapshot),
                   evidence_home=args.evidence_home, instructions=args.instructions, locks=args.lock,
                   preferences=args.preferences, workspace=args.workspace, project=args.project,
                   semantic=semantic, repositories=repositories, online=args.online, search_github=args.search_github)
