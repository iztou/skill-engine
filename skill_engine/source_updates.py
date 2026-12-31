"""Review one multi-implementation guide at a time. Routes never scan or approve anything."""

from collections import Counter
from contextlib import closing
from difflib import unified_diff
from hashlib import sha256
import hmac
from pathlib import Path

from . import audit, variants
from .manager import Manager
from .policy import Policy, agent_id
from .source_editor import SourceInvalid, serialize
from .source_registry import ERRORS, Registry, failure_reason, metadata, parse_registry, registered_source
from .variant_rules import profile
from .version_store import Store, digest, original, read_object
from .workspace import Conflict

ACTIONS = {"source_health", "source_history", "source_update_preview", "source_update_save"}


def policy_for(service, agent, registry):
    state = service.workspace.snapshot(agent)
    policy = Policy(
        Manager(service.home), agent, workspace=service.workspace, registry=registry, project=service.project
    )
    policy.rules.update(state["rules"])
    return policy, state


def permitted(policy, state, row):
    if not state["enabled"]:
        return False
    for skill in policy.catalog.skills:
        if skill.name == row["name"] and skill.id in policy.catalog.dynamic:
            return policy(skill).mode == "on_demand"
    return False


def upstream(row):
    """Read only a fixed, non-link, previously registered directory or a scan result."""
    base = Path(row["path"])
    if base.resolve(strict=True) != base:
        raise ValueError("untrusted path")
    if any((d / ".orphaned_at").exists() for d in (base, *base.parents[:4])):
        raise ValueError("inactive implementation")
    text = variants.checked_text(base)
    fields = metadata(base)
    if fields.get("name") != row["name"] or not text.strip():
        raise ValueError("source identity mismatch")
    return text, sha256(text.encode()).hexdigest(), fields.get("version", "")


def baseline(service):
    """Only seed bytes already approved by the pinned registry. Never bless a mismatch."""
    work = service.workspace
    store = Store(work.root)
    with closing(work.db()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        registry = Registry.read(work)
        policies = {}
        for row in registry.data.get("sources", []):
            if not row.get("dynamic") or row.get("source_disabled") or row.get("snapshot"):
                continue
            try:
                if store.versions(row):
                    continue
                agent = agent_id(row["agents"][0])
                if agent not in policies:
                    policies[agent] = policy_for(service, agent, registry)
                if not permitted(*policies[agent], row):
                    continue
                text, fingerprint, _ = upstream(row)
                if fingerprint == row["guide_sha256"]:
                    store.save([store.prepare(row, text)])
            except ERRORS:
                # Show damaged or missing archives in health, without stopping healthy peers.
                continue


def options(service, agent, rows):
    from .discovery import Inventory

    inventory = Inventory(service, agent)
    inventory.collect()
    taken = {r["path"] for r in rows}
    choices = {}
    for base, aliases in inventory.locations.items():
        if str(base) in taken or base in inventory.known:
            continue
        item, _ = inventory.candidate(base, aliases)
        if item["status"] or item["kind"] not in {"agent", "plugin", "app"}:
            continue
        choices.setdefault((item["name"], item["provider"]), []).append(item)
    return choices


def match(row, text):
    rule = profile(row["name"], Path(row["path"]), row["provider"], text)
    if not rule or rule["label"] != row["label"]:
        raise SourceInvalid("该指南不能确认是原实现。请核对提供方与用途，必要时重新发现。")
    return rule


def candidates(row, offers):
    for candidate in offers.get((row["name"], row["provider"]), []):
        item = dict(row, path=candidate["path"], root=candidate["path"])
        try:
            text, sha, version = upstream(item)
            match(item, text)
        except ERRORS:
            continue
        yield dict(id=candidate["id"], path=item["path"], version=version, sha256=sha)


def health(store, rows, registry, agent, policy, state, offers):
    result = []
    for i, row in enumerate(rows):
        if not row.get("dynamic") or agent_id(row["agents"][0]) != agent:
            continue
        allowed = permitted(policy, state, row)
        item = dict(
            id=i,
            revision=registry.revision,
            name=row["name"],
            provider=row["provider"],
            label=row["label"],
            path=row["path"],
            version=row.get("version", ""),
            sha256=row["guide_sha256"],
            candidates=[],
            current_version="",
            current_sha256="",
            approved=0,
            archive="missing",
            permitted=allowed,
            snapshot=row.get("snapshot", False),
            disabled=row.get("source_disabled", False),
        )
        try:
            history = store.versions(row)
            item["approved"] = len(history)
            if any(r["registration"]["guide_sha256"] == row["guide_sha256"] for r in history):
                read_object(store.root, row["guide_sha256"])
                item["archive"] = "verified"
        except ERRORS:
            item["archive"] = "invalid"
        try:
            _, fingerprint, version = upstream(row)
            item.update(current_sha256=fingerprint, current_version=version)
            live = (
                "healthy"
                if fingerprint == row["guide_sha256"]
                else "rejected"
                if fingerprint == row.get("rejected_sha256")
                else "changed"
            )
        except ERRORS as exc:
            live = failure_reason(exc)
        if live in {"missing", "inactive"} and offers:
            item["candidates"] = list(candidates(row, offers))
            if item["candidates"]:
                live = "moved"
        item["upstream_status"] = live
        if item["disabled"] or not allowed:
            status = "disabled"
        elif item["snapshot"]:
            try:
                registered_source(row, i, store.root).verify()
                status = "snapshot"
            except ERRORS as exc:
                status = failure_reason(exc)
        else:
            status = live
        item["status"] = status
        result.append(item)
    return dict(revision=registry.revision, items=result, counts=dict(Counter(x["status"] for x in result)))


def history(store, row):
    items = []
    records = store.versions(row)
    exact = digest(original(row))
    same = [r["id"] for r in records if r["registration"]["guide_sha256"] == row["guide_sha256"]]
    active = exact if exact in same else next(iter(same), None)
    for record in records:
        data = record["registration"]
        try:
            read_object(store.root, data["guide_sha256"])
            valid = True
        except ERRORS:
            valid = False
        items.append(
            dict(
                id=record["id"],
                ts=record["ts"],
                sha256=data["guide_sha256"],
                version=data.get("version", ""),
                path=data["path"],
                valid=valid,
                active=record["id"] == active,
            )
        )
    return dict(versions=items)


def handle(editor, action, data):
    agent = data["agent"]
    if agent not in editor.work.agents():
        raise SourceInvalid("请选择已有的 Agent。")
    if action == "source_update_save":
        with closing(editor.work.db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return dispatch(editor, action, data, db)
    return dispatch(editor, action, data)


def dispatch(editor, action, data, db=None):
    service, work, agent = editor.service, editor.work, data["agent"]
    store = Store(work.root)
    registry = Registry.read(work)
    rows = list(registry.data.get("sources", []))
    policy, state = policy_for(service, agent, registry)
    if action == "source_health":
        if set(data) - {"agent", "scan"} or type(data.get("scan", False)) is not bool:
            raise SourceInvalid("请检查扫描选项。")
        offers = options(service, agent, rows) if data.get("scan") else {}
        return health(store, rows, registry, agent, policy, state, offers)
    if data["revision"] != registry.revision:
        raise Conflict("stale registry")
    index = data["id"]
    if type(index) is not int or not 0 <= index < len(rows):
        raise SourceInvalid("来源编号无效。")
    row = rows[index]
    if not row.get("dynamic") or agent_id(row["agents"][0]) != agent:
        raise SourceInvalid("只接受目标 Agent 已登记的多实现来源。")
    expected = {"agent", "id", "revision"}
    if action == "source_history":
        if set(data) != expected:
            raise SourceInvalid("历史查询参数无效。")
        return history(store, row)
    save = action == "source_update_save"
    op = data["op"]
    expected.add("op")
    if save:
        expected.add("token")
    if op in {"rollback", "relocate"}:
        expected.add("version" if op == "rollback" else "candidate")
    if expected != set(data) or op not in {"accept", "reject", "rollback", "disable", "enable", "relocate"}:
        raise SourceInvalid("更新请求无效。")
    try:
        return review(editor, store, registry, rows, index, op, data, save, policy, state, db)
    except ERRORS as exc:
        if save:
            raise Conflict("preview no longer valid") from exc
        if isinstance(exc, SourceInvalid):
            raise
        raise SourceInvalid("无法核验此版本，请检查源文件、快照与授权。") from exc


def review(editor, store, registry, rows, index, op, data, save, policy, state, db):
    row = rows[index]
    if op != "disable" and not permitted(policy, state, row):
        raise SourceInvalid("当前策略、部署或暂停状态不允许启用此来源。")
    if row.get("source_disabled") and op != "enable":
        raise SourceInvalid("实现已禁用，请先明确恢复。")
    current, intent = dict(row), original(row)
    # A corrupt or missing archive cannot prevent an immediate local stop.
    approved = [] if op == "disable" else store.versions(row)
    try:
        old_text = (
            read_object(store.root, row["guide_sha256"])
            if any(r["registration"]["guide_sha256"] == row["guide_sha256"] for r in approved)
            else ""
        )
    except ERRORS:
        old_text = ""
    text, changed = old_text, None
    warnings = []
    if op == "relocate":
        offers = options(editor.service, data["agent"], rows)
        found = [item for item in candidates(row, offers) if item["id"] == data["candidate"]]
        if len(found) != 1:
            raise SourceInvalid("未找到唯一、有效的新位置，请重新检查路径。")
        intent.update(path=found[0]["path"], root=found[0]["path"])
    if op in {"accept", "relocate", "reject"}:
        text, sha, version = upstream(intent)
        if op == "reject":
            if sha == row["guide_sha256"]:
                raise SourceInvalid("内容未变化，无需拒绝。")
            current.update(rejected_sha256=sha)
            warnings.append("该更新将继续隔离，不移除、覆盖原文件，也不切换到其他实现。")
        else:
            rule = match(intent, text)
            current = variants.register(dict(intent, version=version), rule)
            if current["guide_sha256"] != sha:
                raise Conflict("source changed")
            changed = text
            if not old_text:
                warnings.append("缺少原始指南快照。以下为新版全文，无法还原此前的差异。")
    elif op == "rollback":
        chosen = next((r for r in approved if r["id"] == data["version"]), None)
        if not chosen:
            raise SourceInvalid("此历史版本已过期。")
        past = chosen["registration"]
        text = read_object(store.root, past["guide_sha256"])
        current = dict(past, path=row["path"], root=row["root"], snapshot=True)
        warnings.append(
            "仅切换引擎使用的 SKILL.md，不会更改上游。旧版指南可能与当前应用不兼容，附件读取将被禁用。"
        )
    elif op == "disable":
        current["source_disabled"] = True
        warnings.append("暂停使用这一实现，其他用途保持可用。")
    elif op == "enable":
        if not current.pop("source_disabled", False):
            raise SourceInvalid("此实现未被禁用。")
        warnings.append("恢复对已批准版本的访问，上游变化仍需另行核对。")

    if op not in {"reject", "disable"}:
        current["generation"] = digest([registry.revision, index, op, current])
    rows[index] = current
    raw = serialize(registry, rows, index, "edit")
    proposed = Registry(raw, parse_registry(raw), store.root)
    if op in {"accept", "relocate", "rollback", "enable"}:
        next_policy, next_state = policy_for(editor.service, data["agent"], proposed)
        if not permitted(next_policy, next_state, current):
            raise SourceInvalid("目标版本不满足当前策略、宿主或来源限制。")
        if op != "enable":
            registered_source(current, index, store.root).verify()
    diff = "\n".join(
        unified_diff(
            old_text.splitlines(),
            text.splitlines(),
            fromfile="当前批准版本",
            tofile="待核对版本",
            lineterm="",
        )
    )
    if old_text != text and not diff:
        diff = "仅换行格式发生变化。"
    rules = {
        k: dict(before=row.get(k), after=current.get(k))
        for k in ("path", "version", "hosts", "intents", "requires", "tasks")
        if row.get(k) != current.get(k)
    }
    preview = dict(
        name=row["name"],
        label=row["label"],
        op=op,
        warnings=warnings,
        changes=rules,
        before=row["guide_sha256"],
        after=sha256(text.encode()).hexdigest() if text else "",
        diff=diff,
        path=current["path"],
    )
    try:
        live_sha = upstream(row)[1]
    except ERRORS as exc:
        live_sha = failure_reason(exc)
    proof = digest([registry.revision, proposed.revision, state, live_sha, index, op, preview, approved])
    token = hmac.digest(editor.key, proof.encode(), "sha256").hex()
    if not save:
        return dict(preview, token=token)
    if not isinstance(data["token"], str) or not hmac.compare_digest(token.encode(), data["token"].encode()):
        raise Conflict("stale update")
    pending = []
    if changed is not None:
        pending.append(store.prepare(current, changed))
        registered_source(current, index, store.root).verify()
    audit.entry(
        db, data["agent"], "version_" + op, row["name"] + " · " + row["label"], revision=proposed.revision
    )
    store.save(pending, lambda: editor.commit(registry, raw, token, data["token"]))
    return {"ok": True, "revision": proposed.revision}
