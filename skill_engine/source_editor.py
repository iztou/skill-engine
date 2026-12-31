"""Authenticated console editor for the active workspace's source registry."""
from contextlib import closing
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import tempfile

from .manager import Manager
from .policy import Policy, agent_id
from .retrieval import norm
from .source_registry import ERRORS, Registry, parse_registry, registered_source
from . import audit
from .workspace import Conflict

FIELDS = ("name", "kind", "provider", "path", "root", "version", "agents", "priority")
MESSAGES = {
    "untrusted path": "技能目录必须位于可信根目录内。根目录请填写真实路径，不能使用软链接。",
    "invalid source document": "目录内需要普通文件 SKILL.md，不能使用文件软链接。",
    "source identity mismatch": "技能名称与 SKILL.md 文件头中的 name 不一致，或文件头缺失。",
    "missing source version": "未找到可核对的技能版本，请检查 SKILL.md 或清空参考版本。",
    "invalid source priority": "优先级必须是 0 到 999 的整数。",
    "expected absolute non-root source path": "目录请使用绝对路径或 ~/ 开头的路径，不能使用根目录或 ..。",
    "source registry too large": "来源登记文件超过 1 MiB。",
    "invalid agent ID": "Agent 标识无效。",
    "duplicate metadata field": "SKILL.md 文件头含有重复字段。",
}


class SourceInvalid(ValueError):
    """Safe, user-facing validation message."""


def explanation(exc):
    if isinstance(exc, (FileNotFoundError, NotADirectoryError)):
        return "找不到技能目录或可信根目录，请检查路径。"
    if isinstance(exc, PermissionError):
        return "没有权限访问该目录。"
    return MESSAGES.get(str(exc), "请检查来源类型、技能名称、目录和 SKILL.md 文件头。")


def validate_input(entry):
    if not isinstance(entry, dict) or set(entry) != set(FIELDS):
        raise SourceInvalid("来源字段不完整。")
    row = {k: entry[k] for k in FIELDS}
    for key in ("name", "kind", "provider", "path", "root", "version"):
        value = row[key]
        if not isinstance(value, str) or not value.isprintable() or value != value.strip():
            raise SourceInvalid("请检查文本字段，去除首尾空格和控制字符。")
    if not re.fullmatch(r"[a-zA-Z0-9_+.~-]{0,80}", row["version"]):
        raise SourceInvalid("参考版本请使用字母、数字或 . _ - + ~ 。")
    if row["agents"] is None:
        row.pop("agents")
    elif not isinstance(row["agents"], list) or not row["agents"] or not all(
            isinstance(a, str) and a for a in row["agents"]):
        raise SourceInvalid("请至少选择一个 Agent，或明确选择全部。")
    else:
        row["agents"] = list(dict.fromkeys(agent_id(a) for a in row["agents"]))
    return row


def describe(row, index, root=None):
    source = registered_source(row, index, root)
    result = dict(id=index, name=source.name, kind=source.kind, provider=source.provider,
                  path=row["path"], root=row["root"], version=source.version, priority=source.priority,
                  agents=[agent_id(a) for a in row["agents"]] if "agents" in row else None,
                  valid=False, error="", resolved="", current_version="")
    if source.variant:
        result.update(dynamic=True, variant={k: source.variant[k] for k in ("label", "agents", "intents", "requires")})
    try:
        base, fields = source.verify()
        result.update(valid=True, resolved=str(base), current_version=fields.get("version", ""))
    except ERRORS as exc:
        result["error"] = explanation(exc)
    return result


def serialize(previous, rows, index, op):
    """Patch one conventional array table, with a round-trip check for other TOML layouts."""
    data = dict(previous.data)
    if rows:
        data["sources"] = rows
    else:
        data.pop("sources", None)

    def block(row):
        return "[[sources]]\n" + "".join(
            f"{key} = {json.dumps(value, ensure_ascii=False)}\n" for key, value in row.items())

    text = previous.raw.decode("utf-8")
    if op == "add":
        text += (("\n" if text.endswith("\n") else "\n\n") if text else "") + "\n".join(block(row) for row in rows[index:])
    else:
        spans = list(re.finditer(r"(?m)^[ \t]*\[\[\s*sources\s*\]\]", text))
        if len(spans) == len(previous.data["sources"]):
            start = spans[index].start()
            end = spans[index+1].start() if index+1 < len(spans) else len(text)
            text = text[:start] + (block(rows[index]) + "\n" if op == "edit" else "") + text[end:]
    try:
        if parse_registry(text.encode()) == data:
            return text.encode()
    except ERRORS:
        pass
    # Inline arrays or quoted table names need canonical serialization.
    header = ("ego_lite = " + json.dumps(data["ego_lite"]) + "\n") if "ego_lite" in data else ""
    raw = (header + "\n".join(block(row) for row in rows)).encode()
    if parse_registry(raw) != data:
        raise SourceInvalid("无法安全保存登记文件。")
    return raw


def atomic_write(path, raw):
    if path.is_symlink() or path.parent.is_symlink():
        raise SourceInvalid("登记文件和备份均不能使用软链接。")
    fd, temporary = tempfile.mkstemp(prefix=".sources-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def resolve(manager, agent, project, registry, names):
    policy = Policy(manager, agent, project=project, registry=registry)
    catalog = policy.catalog
    result = {}
    for skill in catalog.skills:
        key = norm(skill.name)
        if key not in names:
            continue
        origin = catalog.origin(skill, details=True)
        active = next((e for e in origin["entries"] if e["selected"]), {})
        label = origin["provider"]
        if active.get("priority", -1) >= 0:
            label += f'（优先级 {active["priority"]}）'
        result[key] = (label, origin["path"], origin["reason"])
    return result


def impact(service, previous, proposed, old, new):
    """Preview the same per-agent resolution used by routing, including physical links."""
    rows = [r for r in (old, new) if r]
    agents = set()
    projects = set()
    for row in rows:
        scope = row["agents"] if "agents" in row else service.workspace.agents()
        agents.update(agent_id(a) for a in scope)
        if row["kind"] == "project":
            projects.add(Path(row["root"]).expanduser())
        else:
            projects.add(service.project)
    names = {norm(r["name"]) for r in rows}
    manager = Manager(service.home)
    warnings, effects = [], []
    for project in sorted(projects):
        for agent in sorted(agents):
            before = resolve(manager, agent, project, previous, names)
            after = resolve(manager, agent, project, proposed, names)
            for name in sorted(names):
                key = f"{agent} · {name}"
                if len(projects) > 1:
                    key += f"（{project}）"
                prev = before.get(name, ("未登记", "", ""))
                curr = after.get(name, ("未登记", "", ""))
                if curr[2] == "duplicate_name":
                    warnings.append(key + " 的最高优先级并列或中央库重名，路由将被拦截。")
                elif curr[2] == "untrusted_path":
                    warnings.append(key + " 的来源校验失败或现有部署指向其他目录，路由将被拦截。")
                elif not curr[0]:
                    warnings.append(key + " 的来源或部署路径无法核实，路由将被拦截。")
                elif prev != curr:
                    effects.append(f"{key}　{prev[0] or '冲突'} → {curr[0]}")
    return warnings, effects


class SourceEditor:
    def __init__(self, service):
        self.service = service
        self.work = service.workspace
        self.key = secrets.token_bytes(32)
        from .source_updates import baseline
        baseline(service)

    def call(self, action, payload):
        try:
            from .source_updates import ACTIONS, handle
            if action in ACTIONS:
                return handle(self, action, payload)
            if action == "trial":
                from .discovery import trial
                if set(payload) - {"capabilities"} != {"agent", "query", "revision", "ids"}:
                    raise SourceInvalid("试路由参数无效。")
                return trial(self.service, payload)
            if action in ("discover", "import_preview", "import_save"):
                return self.batch(action, payload)
            if action == "registry":
                if payload:
                    raise SourceInvalid("查看登记无需参数。")
                snapshot = Registry.read(self.work)
                return dict(revision=snapshot.revision, project=str(self.service.project),
                            ego_lite=snapshot.data.get("ego_lite", True),
                            entries=[describe(row, i, self.work.root) for i, row in enumerate(snapshot.data.get("sources", []))])
            if action == "source_preview":
                return self.change(payload, False)
            if action != "source_save":
                raise SourceInvalid("操作无效。")
            # Share the workspace writer lock across independently launched consoles.
            with closing(self.work.db()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                return self.change(payload, True, db)
        except (Conflict, SourceInvalid):
            raise
        except ERRORS as exc:
            raise SourceInvalid(explanation(exc)) from exc

    def batch(self, action, payload):
        from .discovery import prepare
        expected = {"agent"}
        if action != "discover":
            expected.update(("revision", "ids", "priority"))
            if payload.get("dynamic") is True:
                expected.add("dynamic")
        if action == "import_save":
            expected.add("token")
        if payload.keys() != expected:
            raise SourceInvalid("批量登记参数不完整或含未授权的字段。")
        result = prepare(self.service, payload)
        if action == "discover":
            return result
        previous, raw, preview = result
        proof = json.dumps(["batch", payload["revision"], previous.revision, preview,
                            Registry(raw, {}).revision], sort_keys=True).encode()
        token = hmac.digest(self.key, proof, "sha256").hex()
        if action == "import_preview":
            return dict(preview, token=token)
        with closing(self.work.db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not isinstance(payload["token"], str) or not hmac.compare_digest(token.encode(), payload["token"].encode()):
                raise Conflict("stale preview")
            from .version_store import Store
            from .source_updates import upstream
            store = Store(self.work.root)
            staged = []
            if payload.get("dynamic"):
                added = parse_registry(raw)["sources"][len(previous.data.get("sources", [])):]
                for row in added:
                    text, sha, _ = upstream(row)
                    if row["guide_sha256"] != sha:
                        raise Conflict("changed on acceptance")
                    staged.append(store.prepare(row, text))
            audit.entry(db,payload["agent"],"source_import",count=len(preview["entries"]),
                        revision=Registry(raw,{}).revision)
            store.save(staged, lambda: self.commit(previous, raw, token, payload["token"]))
        return {"ok": True, "count": len(preview["entries"])}

    def change(self, payload, save, db=None):
        op = payload.get("op")
        expected = {"revision", "op"}
        if op != "add":
            expected.add("id")
        if op != "delete":
            expected.add("entry")
        if save:
            expected.add("token")
        if op not in ("add", "edit", "delete") or set(payload) != expected:
            raise SourceInvalid("请先核验要保存的来源变更。")

        previous = Registry.read(self.work)
        if payload["revision"] != previous.revision:
            raise Conflict("stale registry")
        rows = list(previous.data.get("sources", []))
        index = payload.get("id", len(rows))
        if op != "add" and (type(index) is not int or not 0 <= index < len(rows)):
            raise SourceInvalid("来源编号无效。")
        old = rows[index] if op != "add" else None
        new = None
        if old and old.get("dynamic") and op != "delete":
            raise SourceInvalid("多实现来源只能整组移除后重新登记。")
        if op == "delete":
            entry = describe(rows.pop(index), index)
            if old.get("dynamic"):
                rows = [r for r in rows if not (r.get("dynamic") and norm(r["name"]) == norm(old["name"])
                        and r["agents"] == old["agents"])]
        else:
            new = validate_input(payload["entry"])
            entry = describe(new, index)
            if not entry["valid"]:
                raise SourceInvalid(entry["error"])
            rows[index:index+1] = [new]

        raw = serialize(previous, rows, index, op)
        proposed = Registry(raw, parse_registry(raw))
        warnings, effects = impact(self.service, previous, proposed, old, new)
        if old and old.get("dynamic"):
            warnings.append(f"将移除此 Agent 下该组全部 {len(previous.data['sources'])-len(rows)} 个实现的登记，不删除原文件。")
        if new and entry["version"] and entry["version"] != entry["current_version"]:
            warnings.append("参考版本与当前版本不同，保存后将显示版本变化。")
        if new and new["kind"] == "project":
            root = Path(new["root"]).expanduser()
            if not self.service.project.is_relative_to(root):
                warnings.append("此项目在控制台当前目录之外。预览采用登记的项目根目录。")
        if not effects and not warnings:
            effects.append("当前生效来源保持不变。")
        preview = dict(entry=entry, warnings=warnings, effects=effects)
        # Bind confirmation to the original file, proposed contents and rechecked destination.
        proof = json.dumps([previous.revision, proposed.revision, index, op, preview],
                           sort_keys=True).encode()
        token = hmac.digest(self.key, proof, "sha256").hex()
        if not save:
            return dict(preview, token=token)
        target = new or old
        scopes = target.get("agents") or ["*"]
        size = len(previous.data["sources"])-len(rows) if op=="delete" else 1
        for scope in scopes:
            audit.entry(db,scope,"source_"+op,target["name"],count=size,revision=proposed.revision)
        self.commit(previous, raw, token, payload["token"])
        return {"ok": True}

    def commit(self, previous, raw, token, supplied):
        if (not isinstance(supplied, str)
                or not hmac.compare_digest(token.encode(), supplied.encode())
                or Registry.read(self.work).revision != previous.revision):
            raise Conflict("stale preview")
        if raw != previous.raw:
            if previous.raw:
                atomic_write(self.work.root / "sources.toml.bak", previous.raw)
            atomic_write(self.work.root / "sources.toml", raw)
