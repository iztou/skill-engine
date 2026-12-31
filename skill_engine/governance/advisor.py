"""Conservative proposals for review. Nothing in this module authorizes an operation."""
from collections import defaultdict, deque
import re

from . import assessment


_REFERENCE = re.compile(r"\b(?:one[- ]shot display|display only|static (?:quick )?reference|"
                        r"reference card|cheat sheet|show (?:a )?scoreboard)\b|仅展示|静态速查|只显示", re.I)


def _guard(row):
    usage = row.get("usage") or {}
    reasons = []
    if row["protected"] and not row.get("composition_role"):
        reasons.append("存在调用或用户指令依赖" + ("，被 " + "、".join(row["required_by"]) + " 引用"
                                        if row["required_by"] else "，须保留原入口"))
    if row.get("preference") == "keep":
        reasons.append("用户已对这一版标记保留")
    if usage.get("critical") or usage.get("positive"):
        reasons.append("现有正常流量中有关键或正向使用反馈")
    if row["presets"] or row["has_note"] or row["tags"]:
        reasons.append("本地预设、备注或标签需要保留")
    if row["counts"]["scripts"]:
        reasons.append(f'包含 {row["counts"]["scripts"]} 个脚本，静态相似度不能替代工具')
    if any(path.startswith("rules/") for path in row["assets"]):
        reasons.append("有单独维护的规则集，需保留专用约束")
    if role := row.get("composition_role"):
        reasons.append({
            "member": "保留 Git 原件，供组合入口 ponytail-quality 继续同步。",
            "entry": "这是已发布的组合入口，变更请通过组合管理。",
            "inactive": "组合已解除，保留本地登记以便复用历史。",
            "invalid": "组合关系待核对，暂时保留相关文件。",
        }[role])
    return reasons


def _unsafe(row):
    return (not row["hash"] or not row["enabled"] or row["status"] != "ok" or row["codex"] == "collision"
            or any(t["status"] not in ("linked", "recorded", "copy_equal") or t.get("recorded", "ok") != "ok"
                   for t in row["deployments"]))


def _representatives(rows):
    """Prefer a protected, bound and more widely installed representative. Never drop the whole group."""
    groups = defaultdict(list)
    for row in rows:
        if row["hash"] and not _unsafe(row) and not row.get("composition_role"):
            groups[row["hash"]].append(row)
    return {digest: max(group, key=lambda r: (bool(_guard(r)), r["codex"] == "linked", r["source_type"] == "git",
                                              len(r["deployments"]), r["id"]))
            for digest, group in groups.items() if len(group) > 1}


def _group_migration(row, index, destinations):
    """Only references *inside* one verified migration may travel with the group."""
    change = row["upstream"]
    if (change["status"] != "merged" or not change.get("commit") or not row["required_by"]
            or row.get("instructed") or (change.get("historical_guide") is False and not change.get("description_only"))
            or _guard(dict(row, protected=False))):
        return False
    repo = change["repo"].lower()
    parents = destinations[(repo, change["merged_into"])]
    if len(parents) != 1 or parents[0]["upstream"].get("revision") != change.get("revision"):
        return False
    internal = {parents[0]["id"]}
    for r in index.values():
        other = r["upstream"]
        if (other["status"] == "merged" and other["repo"].lower() == repo and
                all(other.get(k) == change.get(k) for k in ("commit", "revision", "merged_into"))):
            internal.add(r["id"])
    names = set(row["required_by"])
    callers = [r for r in index.values() if r["name"] in names]
    return len(callers) == len(names) and all(r["id"] in internal for r in callers)


def _one(row, pairs, index, representatives, destinations):
    remote = row["upstream"]
    state = remote["status"]
    reasons, risks, peers = _guard(row), [], []
    usage = row.get("usage") or {}
    fixed = bool(reasons)
    grouped = _group_migration(row, index, destinations)
    if grouped:
        reasons = ["引用方均在同一次上游合并内，只能整组迁移"]
        risks.append("旧版主入口或同组技能仍在调用，不能逐个撤下")
    unresolved = assessment.pending_dependencies(row)
    if unresolved:
        risks.append("仍有依赖待核实，包括 " + "、".join(unresolved[:3]))
    if usage.get("selections"):
        risks.append(f'本工作区曾在正常流量中选择 {usage["selections"]} 次，变更前应复核用途')
    if remote.get("missing_assets"):
        risks.append("上游缺少本地文件，如 " + "、".join(remote["missing_assets"][:3]))
    if remote.get("tree_equal") is False:
        risks.append("当前目录与上游未证实完全一致，需逐文件检查本地差异")
    if remote.get("host_requirements"):
        risks.append("新版新增宿主依赖，如 " + "、".join(remote["host_requirements"][:3]))
    if remote.get("description_only"):
        risks.append("触发描述不同，需比对原有调用条件")
    if remote.get("prior_differences"):
        risks.append("与撤下前完整目录的差异包括 " + "、".join(remote["prior_differences"][:3]))
    if remote.get("confidence") == "candidate":
        risks.append("仅找到同名候选，不能证明安装来源，需核实作者、正文和资源")
    if state in ("conflict", "unreachable", "missing"):
        risks.extend(remote["evidence"][:1])
    if row["codex"] == "disabled":
        risks.append("Codex 已禁用这一入口，不能推断其他 Agent 也已停用")
    apps = {t["application"] for t in [*row["deployments"], *row.get("codex_links", [])] if t.get("application")}
    if apps:
        risks.append("入口由应用 " + "、".join(sorted(apps)) + " 提供，保留应用文件和链接，只核对旧登记")
    for t in row["deployments"]:
        if t.get("shared_with"):
            risks.append("同一部署路径供多个 Agent 使用，变更会影响其他入口")
            break
    ready = False
    archive_blocked = False
    rep = representatives.get(row["hash"])
    conflicts = [p for p in pairs if p["kind"] == "conflict"]
    combined = [p for p in pairs if p["combination"] and p["kind"] == "overlap"]

    def related(pair):
        return index[pair["right"] if pair["left"] == row["id"] else pair["left"]]

    def compare(selected):
        for rel in selected:
            peer = related(rel)
            peers.append(peer["name"])
            if rel["evidence"]:
                reasons.append(f'{peer["name"]} · {rel["evidence"][0]}')

    # The primary next step and the local value judgment are separate. A useful
    # skill can require a new source without being a retirement candidate.
    if _unsafe(row) or apps:
        retention = "review"
        reasons.append("存在缺件、停用、外部接管或部署异常，需先确认归属和完整性")
    elif fixed and not grouped:
        retention = "keep"
    elif rep is row and any(p["kind"] == "duplicate" for p in pairs):
        retention = "keep"
        reasons.append("同指纹组保留一个主入口，避免同时移除所有副本")
    elif state == "merged":
        key = (remote["repo"].lower(), remote["merged_into"])
        targets = [r for r in destinations[key] if r["id"] != row["id"]]
        transfer = remote.get("material_transfer", {})
        reasons.extend(remote["evidence"])
        if transfer.get("reference_status") == "empty":
            retention = "review"
            reasons.append("主技能指向空文件，没有可核对的承接内容")
        elif len(targets) == 1 and not _unsafe(targets[0]):
            main = targets[0]
            peers.append(main["name"])
            ref = assessment.reference(remote)
            retention = "replace"
            missing = {d["agent"] for d in row["deployments"]} - {
                d["agent"] for d in main["deployments"] if d["status"] in ("linked", "copy_equal")}
            if missing:
                risks.append("主技能尚未确认在这些 Agent 上可用 · " + "、".join(sorted(missing)))
            ready = (not grouped and not missing and row["codex"] != "unknown"
                     and transfer.get("reference_status") == "identical" and bool(remote.get("revision"))
                     and not assessment.unverified_assets(row)
                     and (row["codex"] != "linked" or main["codex"] == "linked")
                     and main["upstream"].get("revision") == remote.get("revision")
                     and main["upstream"].get("tree_equal") is True and ref in main["assets"]
                     and remote.get("historical_guide") is not False
                     and not unresolved and not usage.get("selections"))
            reasons.append(f'上游主技能 {main["name"]} 已接收 {ref}')
            if not ready:
                risks.append(f'先核对主技能版本、部署和 {ref}，当前不能直接清理旧入口')
            else:
                risks.append("主技能已有对应资料，仍须确认各 Agent 的替代入口可用")
        else:
            retention = "review"
            reasons.append("没有唯一可用的本地主技能，需先确认替代入口")
    elif state == "removed":
        reasons.extend(remote["evidence"])
        if conflicts:
            retention = "review"
            compare(conflicts)
            reasons.append("规则或适用条件存在冲突，须确认归档不会丢失例外要求")
        elif remote.get("prior_tree_equal") is False:
            retention = "review"
            reasons.append("本地目录与上游撤下前版本不同，须核实独有内容")
        elif remote.get("historical_guide") is False:
            retention = "review"
            reasons.append("本地指南和撤下前的上游版本不同，可能有独有内容")
        elif not remote.get("commit") or remote.get("prior_tree_equal") is not True:
            retention = "review"
            reasons.append("没有核实撤下提交及撤下前完整目录，暂不建议归档")
        elif unresolved or usage.get("selections") or remote.get("history") or remote.get("removal_reason") == "vendor":
            retention = "review"
            reasons.append("使用、调用条件或原作者地址还需确认")
        elif any(path != "SKILL.md" for path in row["assets"]):
            retention = "review"
            archive_blocked = True
            reasons.append("上游已撤下，目录另有附件，须先确认其中的约定与用途")
            risks.append("未被主指南引用的附件也可能包含规则、模板或数据")
        else:
            retention = "archive"
            reasons.append("上游已移除该路径，本地仅见主指南，未发现强引用")
            risks.append("不能由上游删除推断本地无价值，归档前需确认正文要求和实际用途")
    elif conflicts:
        retention = "review"
        compare(conflicts)
        reasons.append("要求或例外条件不同，需要确定各自适用范围")
    elif rep and rep["id"] != row["id"] and any(p["kind"] == "duplicate" and related(p) is rep for p in pairs):
        peers.append(rep["name"])
        reasons.append(f'与 {rep["name"]} 的完整文件指纹相同')
        # Even identical packages can expose different public names and mounts.
        if (not row["deployments"] and row["codex"] == "unlinked" and not row.get("codex_links")
                and not usage.get("selections") and not unresolved
                and state not in ("missing", "conflict", "unreachable")):
            retention = "remove"
            risks.append("复核未登记的外部引用及别名后再决定是否清理副本")
        else:
            retention = "review"
            risks.append("需先核实调用别名、部署及使用记录")
    elif unresolved:
        retention = "review"
        reasons.append("脚本、资源或宿主工具有待核实")
    elif combined:
        retention = "combine"
        compare(combined)
        risks.append("适合共同评审，仍需保留独有资源、调用条件和各自更新源")
    else:
        retention = "on_demand"
        topic = "、".join(row["capabilities"][:3]) or row["name"]
        reasons.append(f"可按任务启用，未发现足以替代「{topic}」的完整副本")

    action = retention
    if not _unsafe(row) and not apps and row.get("preference") != "keep":
        if state == "moved" or state == "matched" and row["source_type"] != "git":
            action = "restore"
            reasons[:0] = remote["evidence"][:2]
            reasons.insert(0, "可复核迁移后的新路径" if state == "moved" else "找到与本地声明同名的上游入口")
        elif state in ("missing", "unreachable", "conflict") or (
                state == "unknown" and row["source_type"] in ("import", "unknown") and not fixed):
            action = "review"
            reasons[:0] = remote["evidence"][:1]
    optional = bool(retention not in ("keep","remove","archive","replace") and not fixed
                    and not _unsafe(row) and not usage.get("selections")
                    and row["assets"] == ["SKILL.md"] and _REFERENCE.search(row.get("description", "")))
    if optional:
        reasons.append("简介说明主要用于静态展示或速查，可评估改为查阅文档")
        risks.append("若取消独立入口，相应快捷命令或帮助指引会失效")
    return dict(action=action, retention=retention, optional_entry=optional, reasons=list(dict.fromkeys(reasons)),
                risks=list(dict.fromkeys(risks)), peers=list(dict.fromkeys(peers)), ready=ready,
                ignored=row.get("preference") == "ignore", group_only=grouped and retention == "replace",
                archive_blocked=archive_blocked)


def _hold(advice, reason, *, retain=False):
    retention = "keep" if retain else "review"
    advice.update(retention=retention,group_only=False,ready=False,peers=[])
    if advice["action"] != "restore":
        advice.update(action=retention)
    advice["reasons"].append(reason)
    advice["risks"].insert(0, reason)


def _protect_dependencies(rows, proposals, destinations):
    """A retained or ignored caller cannot travel with its group. Propagate along actual edges."""
    dependents = defaultdict(list)
    blocked = deque()
    for row in rows:
        advice = proposals[row["id"]]
        if advice["retention"] == "replace":
            source = row["upstream"]
            parent, = destinations[source["repo"].lower(), source["merged_into"]]
            missing = assessment.pending_dependencies(parent)
            upgrade_excluded = parent.get("preference") and parent["upstream"].get("tree_equal") is not True
            if missing:
                _hold(advice, f'主技能 {parent["name"]} 存在未核实的依赖，包括 {"、".join(missing[:3])}')
            elif upgrade_excluded:
                _hold(advice, f'主技能 {parent["name"]} 的原版本已标记保留或忽略，不能依赖更新后的资料', retain=True)
            elif (parent["upstream"].get("revision") != source.get("revision")
                  or not assessment.available(parent,proposals[parent["id"]])):
                _hold(advice, f'主技能 {parent["name"]} 的版本或可用性尚未核实')
        if advice["retention"] != "replace" or advice["ignored"]:
            blocked.append(row["name"])
        if advice["group_only"]:
            for name in row["required_by"]:
                if name != parent["name"]:
                    dependents[name].append(row)
    while blocked:
        caller = blocked.popleft()
        for row in dependents.pop(caller, []):
            advice = proposals[row["id"]]
            if not advice["group_only"]:
                continue
            _hold(advice, f"调用方 {caller} 不能随本组一起迁移，须保留原入口", retain=True)
            blocked.append(row["name"])


def _validate_partners(proposals, index, by_skill, representatives):
    for uid, advice in proposals.items():
        if advice["retention"] == "remove":
            peer = representatives[index[uid]["hash"]]
            if not assessment.available(peer,proposals[peer["id"]]):
                _hold(advice, "相同副本的依赖或可用性尚未核实，保留当前入口")
        elif advice["retention"] == "combine":
            peers = [p["right"] if p["left"]==uid else p["left"] for p in by_skill[uid]
                     if p["kind"]=="overlap" and p["combination"]]
            advice["peers"] = [index[k]["name"] for k in peers if assessment.available(index[k],proposals[k])]
            if not advice["peers"]:
                _hold(advice, "没有确认可用的组合伙伴，需保留原入口")


def recommend(rows, relations):
    by_id = {r["id"]: r for r in rows}
    by_skill = defaultdict(list)
    destinations = defaultdict(list)
    for pair in relations:
        for side in ("left", "right"):
            by_skill[pair[side]].append(pair)
    for row in rows:
        upstream = row["upstream"]
        if upstream["status"] in ("moved", "matched"):
            destinations[(upstream["repo"].lower(), upstream["path"])].append(row)
    reps = _representatives(rows)
    proposals = {uid: _one(row, by_skill[uid], by_id, reps, destinations) for uid, row in by_id.items()}
    _protect_dependencies(rows, proposals, destinations)
    _validate_partners(proposals, by_id, by_skill, reps)
    for uid, row in by_id.items():
        proposals[uid]["assessment"] = assessment.explain(
            row, by_skill[uid], by_id, proposals, destinations, reps.get(row["hash"]))
    return proposals
