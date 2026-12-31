"""Library-scoped composition records. Routing only needs the public projection."""
import json
import os
from pathlib import Path
import re

from .governance.files import read_bytes

NAME = "ponytail-quality"
MEMBERS = ("ponytail-audit", "ponytail-review")
MODES = ("repository", "changes")


def folder(home: Path) -> Path:
    root = home / ".skill-engine" / "compositions" / NAME
    if root.resolve() != root:
        raise ValueError("组合记录目录含链接，已停止。")
    return root


def _check(record, *, planning=False):
    if not isinstance(record, dict) or record.get("name") != NAME or record.get("schema") != 1:
        raise ValueError("组合记录无效。")
    members = record.get("members")
    if (not isinstance(members, dict) or set(members) != set(MEMBERS)
            or type(record.get("active")) is not bool
            or not re.fullmatch(r"[0-9a-f]{64}", str(record.get("version")))
            or not isinstance(record.get("id"), str)
            or not record["id"] and not planning
            or any(not isinstance(s, str) or not s for s in members.values())
            or len({record["id"], *members.values()}) != 3):
        raise ValueError("组合成员身份或版本无效。")
    return record


def read_state(home):
    path = folder(home) / "state.json"
    try:
        state = json.loads(read_bytes(path, 128 * 1024))
    except FileNotFoundError:
        return None
    if isinstance(state, dict) and "pending" in state:
        if state.get("schema") != 1 or state["pending"] not in ("create", "sync", "restore"):
            raise ValueError("操作记录无效。")
        goal = _check(state.get("goal"), planning=True)
        old = state.get("previous")
        op = state["pending"]
        if goal["active"] != (op != "restore") or old is None and op != "create":
            raise ValueError("操作与目标状态不符。")
        if old is not None:
            _check(old)
            keys = ("id", "members", "binding", "root", "agents")
            if (old["active"] != (op != "create")
                    or any(k not in goal or old.get(k) != goal[k] for k in keys)
                    or op == "restore" and goal["version"] != old["version"]):
                raise ValueError("恢复日志中的技能身份或部署范围不匹配。")
        return state
    return _check(state)


def visibility(home: Path) -> dict | None:
    """Do not expose member guides during a cutover or when the bundle was edited."""
    state = read_state(home)
    if state is None:
        return None
    record = state.get("goal", state)
    result = {key: record[key] for key in ("name", "id", "members", "version", "active")}
    if "pending" in state:
        result["invalid"] = True
    elif result["active"]:
        from .composition_builder import read_package, digest
        try:
            if digest(read_package(home / "skills" / NAME)) != result["version"]:
                result["invalid"] = True
        except (ValueError, OSError, RuntimeError):
            result["invalid"] = True
    return result


def records(home):
    """Only inspect the three pilot entries. Never emit raw source URLs or unrelated guides."""
    from .governance.inventory import _managed, package
    from .governance.files import github

    if ((home / "skill-engine.json").exists() or (home / "skills").resolve() != home / "skills"
            or not (home / "skills-manager.db").is_file()):
        raise ValueError("组合管理只支持 Skills Manager 中央库。")
    raw, _ = _managed(home)
    entries = {}
    for item in raw:
        name = item["name"]
        if name.casefold() not in (*MEMBERS, NAME):
            continue
        path = home / "skills" / name
        if (name not in (*MEMBERS, NAME) or name in entries or str(path) != item["central_path"]
                or not item["enabled"] or item["status"] != "ok"):
            raise ValueError("成员同名、停用或目录有冲突，已停止。")
        fingerprint = package(path)["hash"]
        if not fingerprint:
            raise ValueError(f"{name} 的目录无法安全核验。")
        agents = []
        for target in item["targets"]:
            if (target["mode"] != "symlink" or target["status"] != "ok"
                    or target["target_path"] != str(home.parent / ".agents" / "skills" / name)):
                raise ValueError("试点只接受同一共享目录中的正常软链接部署。")
            agents.append(target["tool"])
        if len(agents) != len(set(agents)) or item["presets"]:
            raise ValueError("部署登记重复或技能属于预设，请先核对。")
        entry = dict(name=name, id=item["id"], agents=sorted(agents), deployed=bool(agents),
                     hash=fingerprint, revision=item.get("source_revision") or "",
                     branch=item.get("source_branch") or "", path=item.get("source_subpath") or "",
                     repo=github(item.get("source_ref_resolved")) or github(item.get("source_ref")))
        if name in MEMBERS:
            if (item.get("source_type") != "git" or not entry["repo"]
                    or entry["path"] != "skills/" + name):
                raise ValueError(f"{name} 必须保留可核实的 Git 仓库和原始子目录。")
            entry["mode"] = MODES[MEMBERS.index(name)]
            entry["update"] = item.get("update_status")
            entry["failed"] = bool(item.get("last_check_error"))
        elif (item.get("source_type") != "local" or
              item.get("source_ref") != str(folder(home) / "source" / NAME)):
            raise ValueError("已有同名组合包或本地来源被更换。")
        entries[name] = entry
    return entries


def binding(members):
    """Identity is immutable over synchronization, unlike revision and bytes."""
    return {m["name"]: {key: m[key] for key in ("id", "repo", "branch", "path")} for m in members}


def verify_links(home, entries, agents):
    """Logical rows are not sufficient evidence of native deployment."""
    target = home.parent / ".agents" / "skills"
    if target.resolve() != target or not target.is_dir():
        raise ValueError("共享部署目录丢失或被重新指向。")
    for name in (*MEMBERS, NAME):
        link = target / name
        clients = entries.get(name, {}).get("agents", [])
        if not set(clients) <= set(agents):
            raise ValueError("存在预览以外的部署登记。")
        if clients:
            if not link.is_symlink() or link.resolve(strict=True) != home / "skills" / name:
                raise ValueError(f"{name} 的共享链接异常。")
        elif link.is_symlink() or link.exists():
            raise ValueError(f"{name} 的目标路径已被占用。")
        default = home.parent / ".codex"
        for codex in {default, Path(os.environ.get("CODEX_HOME") or default)}:
            other = codex / "skills" / name
            if other.is_symlink() or other.exists():
                raise ValueError(f"Codex 的独立目录还存在 {name}，需先核实。")
    if NAME not in entries:
        local = home / "skills" / NAME
        if local.is_symlink() or local.exists():
            raise ValueError("组合包同名目录已存在。")


def verify_layout(entries, agents, active):
    for name in (*MEMBERS, NAME):
        if entries.get(name, {}).get("agents", []) != (agents if (name == NAME) == active else []):
            raise ValueError("组合成员的部署范围与预期不符，未自动接管。")


def save(home, state):
    from .source_editor import atomic_write
    raw = json.dumps(state, sort_keys=True, ensure_ascii=False).encode()
    if len(raw) > 128 * 1024:
        raise ValueError("组合记录过大。")
    atomic_write(folder(home) / "state.json", raw)
