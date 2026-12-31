"""Physical assets and logical registrations, deliberately separate from the routing catalog."""
from collections import Counter, defaultdict
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace

from ..manager import Manager
from ..policy import SHARED, codex_switches
from .files import database, github, read_bytes

MAX_FILES = 2048
MAX_LIBRARY = 4096
MAX_PACKAGE = 32 * 1024 * 1024
ERRORS = (OSError, ValueError, RuntimeError)


def package(base):
    """Fingerprint relative paths, executable bits and file bytes. Partial scans never compare equal."""
    if not base or base.is_symlink() or not base.is_dir() or base.resolve() != base:
        raise ValueError("untrusted directory")
    stack, assets, warnings, documents = [base], {}, [], {}
    budget = MAX_PACKAGE
    blobs = {}
    visited = 0
    while stack:
        parent = stack.pop()
        if parent.resolve() != parent:
            raise ValueError("changed directory")
        with os.scandir(parent) as entries:
            for entry in entries:
                path = Path(entry.path)
                rel = path.relative_to(base)
                visited += 1
                if visited > MAX_FILES:
                    raise ValueError("too many files")
                if entry.name == ".DS_Store":
                    continue
                if len(rel.parts) > 12 or entry.is_symlink() or entry.name == ".git":
                    warnings.append("包内含链接、深层目录或版本库，无法验证完整指纹。")
                    continue
                if entry.is_dir(follow_symlinks=False):
                    stack.append(path)
                    continue
                try:
                    data = read_bytes(path, min(256 * 1024, budget) if rel.as_posix() in
                                      {"SKILL.md", "SYNC.md"} else budget)
                    budget -= len(data)
                    assets[rel.as_posix()] = (sha256(data).hexdigest(), bool(path.stat().st_mode & 0o111))
                    # Compare with the remote Git object. The package fingerprint stays SHA-256.
                    blobs[rel.as_posix()] = sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
                    if rel.as_posix() in {"SKILL.md", "SYNC.md"}:
                        documents[rel.name] = data.decode("utf-8")
                except ERRORS:
                    warnings.append("部分文件不可读、超限或发生变化，无法验证完整指纹。")
    guide = documents.get("SKILL.md", "")
    if not guide.strip():
        warnings.append("缺少可读的 SKILL.md，不能判断能力。")
    digest = "" if warnings else sha256(json.dumps(assets, sort_keys=True).encode()).hexdigest()
    return dict(assets=sorted(assets), executables=sorted(p for p, (_, x) in assets.items() if x),
                blobs=blobs, hash=digest, bytes=MAX_PACKAGE-budget,
                sync=documents.get("SYNC.md", ""), guide=guide, readable=bool(guide.strip()),
                warnings=sorted(set(warnings)))


def _managed(home):
    with database(home / "skills-manager.db") as db:
        tables = {x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "skills" not in tables:
            raise ValueError("不是可识别的 Skills Manager 数据库")
        entries = {}
        for row in db.execute("SELECT * FROM skills ORDER BY name,id LIMIT ?", (MAX_LIBRARY + 1,)):
            item = dict(row)
            uid = item["id"]
            if not uid or not item["name"] or uid in entries:
                raise ValueError("invalid skill identity")
            entries[uid] = dict(item, targets=[], tags=[], presets=[], has_note=False)
        if len(entries) > MAX_LIBRARY:
            raise ValueError("技能数量超出单次分析上限")
        if "skill_targets" in tables:
            for t in db.execute("SELECT skill_id,tool,target_path,mode,status FROM skill_targets ORDER BY tool,target_path"):
                if t["skill_id"] in entries:
                    entries[t["skill_id"]]["targets"].append(dict(t))
        if "skill_tags" in tables:
            for uid, tag in db.execute("SELECT skill_id,tag FROM skill_tags ORDER BY tag"):
                if uid in entries:
                    entries[uid]["tags"].append(tag)
        if {"scenarios", "scenario_skills"} <= tables:
            for uid, preset in db.execute("SELECT skill_id,name FROM scenario_skills JOIN scenarios "
                                          "ON scenarios.id=scenario_id ORDER BY name"):
                if uid in entries:
                    entries[uid]["presets"].append(preset)
        if "skill_notes" in tables:
            for uid, in db.execute("SELECT skill_id FROM skill_notes WHERE length(note)>0"):
                if uid in entries:
                    entries[uid]["has_note"] = True
        overrides = {}
        if "settings" in tables:
            row = db.execute("SELECT value FROM settings WHERE key='custom_tool_paths'").fetchone()
            if row:
                try:
                    val = json.loads(row[0])
                    if isinstance(val, dict):
                        overrides = {k: Path(v).expanduser() for k, v in val.items()
                                     if isinstance(v, str) and Path(v).expanduser().is_absolute()}
                except (ValueError, TypeError, RuntimeError):
                    pass
        return list(entries.values()), overrides


def _standalone(home):
    from ..portable_home import check_library, settings
    library = check_library(home / settings(home)["library"])
    with os.scandir(library) as roots:
        for i, _ in enumerate(roots):
            if i >= MAX_LIBRARY:
                raise ValueError("独立库入口数量超出单次分析上限")
    manager = Manager(home)
    items = [dict(id=s.id, name=s.name, description=s.description, central_path=str(manager.paths[s.id]),
                  enabled=s.id not in manager.disabled, status="ok", source_type="local",
                  targets=[], tags=list(s.tags), presets=[], has_note=False)
             for s in manager.skills]
    return items, manager.library, manager.invalid


def _application(path):
    for parent in path.parents:
        if (parent.suffix == ".app" and path.is_relative_to(parent / "Contents")
                and "Resources" in path.relative_to(parent).parts):
            return parent.stem
    return ""


def _applications(library, warnings):
    """Observe existing built-in adapters separately from the manager's stock and counts."""
    from ..sources import registrations
    apps = []
    for source in registrations(SimpleNamespace(library=library), None, "codex", None):
        if source.builtin:
            try:
                base, fields = source.verify()
                apps.append(dict(provider=source.provider, name=source.name,
                                 version=fields.get("version", ""), path=str(base)))
            except ERRORS:
                warnings.append(f"{source.provider} 的应用入口未通过路径或身份校验，未计入应用来源。")
    return apps


def _deployment(target, base, digest, snapshot):
    path = Path(target["target_path"])
    result = dict(agent=target["tool"], path=str(path), target="", application="", mode=target["mode"],
                  recorded=target["status"], status="recorded" if snapshot else "unknown")
    if snapshot or not base or not path.is_absolute():
        return result
    try:
        if path.is_symlink():
            dest = path.resolve(strict=True)
            result.update(target=str(dest), application=_application(dest),
                          status="linked" if dest == base and target["mode"] == "symlink"
                          else "collision")
        elif not path.exists():
            result["status"] = "missing"
        elif target["mode"] == "copy" and digest and path.name == base.name and path.is_dir():
            result["status"] = "copy_equal" if package(path)["hash"] == digest else "copy_changed"
        else:
            result["status"] = "collision"
    except ERRORS:
        result["status"] = "broken"
    return result


def _codex(roots, switches, name, base):
    if not base or switches is None:
        return "unknown", []
    found, links = set(), []
    for root in roots:
        for key in dict.fromkeys((name, base.name)):
            if not key or key.startswith(".") or Path(key).name != key:
                continue
            path = root / key
            if not path.is_symlink() and not path.exists():
                continue
            try:
                dest = path.resolve(strict=True)
                links.append(dict(path=str(path), target=str(dest), application=_application(dest)))
                found.add("linked" if dest == base and (dest / "SKILL.md").is_file() else "collision")
            except ERRORS:
                found.add("collision")
    if "collision" in found:
        return "collision", links
    if not next((enabled for key, enabled in reversed(switches)
                 if key in (name, base / "SKILL.md")), True):
        return "disabled", links
    return ("linked" if found else "unlinked"), links


def _asset(raw, library, snapshot, roots, switches):
    name, uid = raw["name"], raw["id"]
    path = Path(raw["central_path"] or "")
    base = library / path.name
    if not path.is_absolute() or path.name.startswith(".") or not path.name or (
            not snapshot and path.parent != library) or base.is_symlink():
        base = None
    try:
        files = package(base)
    except ERRORS:
        files = None
    if files is None:
        files = dict(assets=[], executables=[], blobs={}, hash="", bytes=0, sync="", guide="", readable=False,
                     warnings=["目录不可信或备份缺件，未读取正文。"])
    repo = ""
    kind = raw.get("source_type") or "unknown"
    if kind == "git":
        repo = github(raw.get("source_ref_resolved")) or github(raw.get("source_ref"))
    deployments = [_deployment(t, base, files["hash"], snapshot) for t in raw["targets"]]
    warnings = files["warnings"]
    if not raw["enabled"] or raw["status"] != "ok":
        warnings.append("中央库已停用或登记异常，磁盘文件不代表当前可用。")
    if any(t["status"] not in ("linked", "copy_equal", "recorded") or t["recorded"] != "ok"
           for t in deployments):
        warnings.append("部署路径缺失、已被接管或内容不一致，先核实实际归属。")
    codex, links = _codex(roots, switches, name, base) if not snapshot else ("unknown", [])
    if codex == "collision":
        warnings.append("Codex 的同名入口指向其他实现，不能按登记路径删除。")
    if kind == "git" and not repo:
        warnings.append("Git 来源非公开格式，未向远端请求。")
    assets = files["assets"]
    counts = dict(files=len(assets), markdown=sum(p.lower().endswith(".md") for p in assets),
                  scripts=sum(p.startswith("scripts/") or p.endswith((".sh", ".py", ".mjs", ".cjs"))
                              for p in assets),
                  references=sum(p.startswith(("references/", "rules/")) for p in assets))
    agents = sorted({x["agent"] for x in deployments})
    shared_agents = sorted(SHARED - set(agents)) if "agents_shared" in agents else []
    return dict(id=uid, name=name, description=(raw.get("description") or "")[:3000],
                base=base, directory=path.name, enabled=bool(raw["enabled"]), status=raw["status"],
                central=str(base) if base else "", registered_hash=raw.get("content_hash") or "",
                source_type=kind, repo=repo, path=raw.get("source_subpath") or "",
                branch=raw.get("source_branch") or "", revision=raw.get("source_revision") or "",
                remote_revision=raw.get("remote_revision") or "", update_status=raw.get("update_status") or "unknown",
                last_checked_at=raw.get("last_checked_at"), last_check_failed=bool(raw.get("last_check_error")),
                tags=raw["tags"], presets=raw["presets"], has_note=raw["has_note"],
                deployments=deployments, agents=agents, counts=counts, shared_agents=shared_agents,
                codex=codex, codex_links=links, **files)


def _compositions(home, rows, warnings):
    from ..composition import MEMBERS, NAME, visibility
    try:
        record = visibility(home)
    except ERRORS:
        warnings.append("无法核实组合登记，暂缓精简相关原件。")
        record = {"invalid": True}
    if not record:
        return
    selected = [r for r in rows if r["name"] in (*MEMBERS, NAME)]
    if (record.get("invalid") or len(selected) != 3 or
            {r["name"]: r["id"] for r in selected} != {NAME: record["id"], **record["members"]}):
        for row in selected:
            row["composition_role"] = "invalid"
        warnings.append("组合包、成员身份或发布状态异常，请到组合管理检查。")
        return
    for row in selected:
        if record["active"]:
            row["composition_role"] = "entry" if row["name"] == NAME else "member"
        elif row["name"] == NAME:
            row["composition_role"] = "inactive"


def collect(home, *, snapshot=False, project=None):
    """In snapshot mode, central_path supplies a basename only. No external lookup or fallback."""
    home = Path(home).expanduser().resolve(strict=True)
    warnings = []
    mode = "snapshot" if snapshot else "live"
    if not snapshot and (home / "skill-engine.json").exists():
        raw, library, invalid = _standalone(home)
        if invalid:
            warnings.append(f"独立目录有 {invalid} 个不合规入口被跳过。")
        overrides, mode = {}, "directory"
    else:
        raw, overrides = _managed(home)
        library = home / "skills"
        if library.is_symlink() or not library.is_dir():
            raise ValueError("缺少可信 skills/ 目录，不能回退到实际安装路径")
    if snapshot:
        warnings.append("备份仅反映登记状态。未读取实时部署、禁用配置或外部链接。")
        roots, switches = [], None
    else:
        codex = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
        switches = codex_switches(codex / "config.toml")
        roots = [codex / "skills", Path.home() / ".agents/skills"]
        roots.extend(overrides[k] for k in ("codex", "agents_shared") if k in overrides)
        if project:
            for parent in (project, *project.parents):
                if parent == Path.home() or parent == parent.parent:
                    break
                roots.extend([parent / ".agents/skills", parent / ".codex/skills"])
                if (parent / ".git").exists():
                    break
        roots = list(dict.fromkeys(roots))
    rows = [_asset(item, library, snapshot, roots, switches) for item in raw]
    if mode == "live":
        _compositions(home, rows, warnings)
    targets = [t for row in rows for t in row["deployments"]]
    shared = defaultdict(set)
    for t in targets:
        shared[t["path"]].add(t["agent"])
    for t in targets:
        t["shared_with"] = sorted(shared[t["path"]] - {t["agent"]})
    matrix = []
    groups = defaultdict(list)
    for row in rows:
        for t in row["deployments"]:
            groups[t["agent"]].append((row["id"], t))
    for tool, items in sorted(groups.items()):
        paths = {t["path"] for _, t in items}
        matrix.append(dict(agent=tool, ids=sorted({uid for uid, _ in items}), deployments=len(items),
                           paths=len(paths), shared_paths=sum(len(shared[p]) > 1 for p in paths),
                           states=dict(Counter(t["status"] for _, t in items))))
    summary = dict(total=len(rows), git=sum(r["source_type"] == "git" for r in rows),
                   source_types=dict(Counter(r["source_type"] for r in rows)),
                   codex_states=dict(Counter(r["codex"] for r in rows)),
                   central_only=sum(not r["deployments"] for r in rows),
                   readable=sum(r["readable"] for r in rows),
                   deployments=len(targets), paths=len(shared), agents=len({t["agent"] for t in targets}),
                   shared_paths=sum(len(tools) > 1 for tools in shared.values()),
                   linked=sum(r["codex"] == "linked" for r in rows),
                   conflicts=sum(r["codex"] == "collision" or any(
                       t["status"] in {"collision", "copy_changed", "broken"} for t in r["deployments"])
                                 for r in rows))
    apps = _applications(library, warnings) if mode == "live" else []
    return dict(mode=mode, skills=rows, warnings=warnings, summary=summary, matrix=matrix, applications=apps)
