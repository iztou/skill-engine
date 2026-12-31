"""Explain the effect of retiring an entry using the final decisions for the whole library."""
from collections import Counter

from . import material
from .dependencies import _ACTIONS


INTENTS = frozenset({"archive", "replace", "remove", "combine", "optional"})


def reference(source):
    folder = source["merged_into"].rstrip("/")
    return source["reference"].removeprefix(folder + "/") if folder else source["reference"]


def unverified_assets(row):
    transfer = row["upstream"].get("material_transfer", {})
    extra = sum(p != "SKILL.md" for p in row["assets"])
    return bool(extra and (transfer.get("total") != extra or len(transfer.get("identical", ())) != extra))


def _intent(advice):
    if advice["archive_blocked"]:
        return "archive"
    if advice["optional_entry"] and advice["retention"] == "on_demand":
        return "optional"
    if advice["action"] == "review" and advice["retention"] == "on_demand":
        return "review"
    return advice["retention"]


def pending_dependencies(row):
    return list(dict.fromkeys(d["target"] for d in row["requires"]
                              if not d["optional"] and d["available"] is not True))


def available(row, advice):
    return bool(row.get("composition_role") not in {"member", "inactive", "invalid"}
                and row["hash"] and row["codex"] != "disabled" and not pending_dependencies(row)
                and _intent(advice) in ("keep","on_demand","combine") and advice["action"] != "review"
                and not advice["ignored"])


def _loss(kind, text, path="", line=0):
    return dict(kind=kind, text=text, path=path, line=line)


def _target(row, ref=""):
    return dict(id=row["id"], name=row["name"], reference=ref)


def _answer(status, text, *targets):
    return dict(status=status, answer=text, targets=list(targets))


def _shared_task(row, other):
    """Require a named task as well as unusual common steps. Broad templates are not sufficient."""
    tasks = set(_ACTIONS) - {"全仓范围", "变更范围"}
    own = tasks.intersection(row["capabilities"])
    peer = tasks.intersection(other["capabilities"])
    named = {k for k in tasks if _ACTIONS[k].search(other["name"].replace("_", " "))}
    return bool(own & (named or (peer if len(peer) == 1 else set())))


def _successor(row, intent, pairs, index, proposals, destinations, rep):
    remote = row["upstream"]
    advice = proposals[row["id"]]
    if intent == "replace":
        main, = destinations[remote["repo"].lower(), remote["merged_into"]]
        ref = reference(remote)
        answer = f'上游主技能 {main["name"]} 的 {ref} 承接该主题。'
        if advice["group_only"]:
            answer += "组内仍有调用，须连同主入口一起迁移。"
        if not advice["ready"]:
            answer += "先核实本地主技能版本、资料和部署。"
        else:
            answer += "本地已核对文件与部署，仍需确认触发方式。"
        return _answer("conditional", answer, _target(main, ref))
    if intent == "optional":
        return _answer("none", "未确认替代入口。可将内容保留为速查文档，原有命令需另行保留。")
    if intent not in INTENTS:
        if intent == "review":
            return _answer("none", "缺少可靠的替代证据，复核前保留原登记。")
        return _answer("retained", f'继续由 {row["name"]} 提供，不需要替换入口。')

    # A skill in the same retirement set is not a fallback. Similarity by itself
    # is not evidence of substitution, even if the embedding score is perfect.
    partial = None
    partners = []
    for pair in pairs:
        uid = pair["right"] if row["id"] == pair["left"] else pair["left"]
        other, decision = index[uid], proposals[uid]
        if not available(other,decision):
            continue
        if intent == "combine":
            if pair["kind"] == "overlap" and pair["combination"]:
                partners.append(_target(other))
        elif pair["kind"] == "duplicate" and other is rep:
            return _answer("duplicate", f'{other["name"]} 保留完整同指纹副本。入口名称和部署仍需单独核对。',
                           _target(other))
        elif pair["kind"] == "covers" and pair.get("covers") == uid:
            partial = _answer("partial", f'{other["name"]} 包含原正文。触发条件与工具可用性未验证，暂不认定可替代。',
                              _target(other))
        elif (not partial and pair["kind"] == "overlap" and pair.get("shared_procedure")
              and _shared_task(row, other)):
            partial = _answer("partial", f'{other["name"]} 有相近任务和共同步骤，可供对照。未确认能接手全部要求。',
                              _target(other))
    if partners:
        labels = "、".join(t["name"] for t in partners)
        return _answer("joint", f'{row["name"]} 与 {labels} 可共用入口，仍由各原技能分别处理任务。', *partners)
    return partial or _answer("none", "未找到经核实的承接方。如果仍需这些任务或约定，请保留原入口。")


def _transfer_losses(row):
    source = row["upstream"]
    transfer = source.get("material_transfer", {})
    status = transfer.get("reference_status")
    if status != "identical":
        text = ("承接资料与旧指南的字节不同，须逐项核对原步骤、参数和示例。"
                if status == "changed" else "未核实承接资料是否保留原指南内容。")
        yield _loss("transfer", text, "SKILL.md")
    if source.get("description_only"):
        yield _loss("trigger", "本地与历史指南的触发描述有差异，旧调用方式可能不再生效。", "SKILL.md")
    for field, label in (("missing","在新版主包中未找到同名或相同内容的附件"),
                         ("changed","同名附件未保留原文件内容"),
                         ("unknown","无法核实附件内容或执行权限")):
        paths = transfer.get(field, [])
        if paths:
            number = ("至少 " if transfer.get("truncated") else "") + str(len(paths))
            yield _loss("transfer", f'{label}，共 {number} 项，包括 {"、".join(paths[:3])}。', paths[0])
    if unverified_assets(row) and not any(transfer.get(k) for k in ("missing","changed","unknown")):
        yield _loss("transfer", "部分本地附件未能核实，须另行对照。")


def _losses(row, intent, successor, advice, index, pairs):
    if intent == "replace":
        yield from _transfer_losses(row)
    if intent in INTENTS:
        if successor["status"] != "duplicate":
            transfer = row["upstream"].get("material_transfer", {})
            peers = [index[t["id"]] for t in successor["targets"][:3]] if intent != "replace" else []
            samples = material.evidence(row, compare=peers, identical=transfer.get("identical", ()),
                                        same_guide=transfer.get("reference_status") == "identical")
            if advice["archive_blocked"]:
                samples.sort(key=lambda sample: sample["kind"] == "guide")
            yield from samples
        name = row["name"]
        if intent == "combine":
            yield _loss("entry", f"若取消 {name}，可能丢失独立参数、适用范围和原更新路径。")
        elif intent == "optional":
            yield _loss("entry", f"取消 {name} 后，通过该名称调用速查或帮助的方式会失效。")
        else:
            yield _loss("entry", f"撤下 {name} 入口后，按旧名称或旧路径发起的调用可能失效。")
    if row["required_by"]:
        yield _loss("dependency", "需维持这些调用方的访问路径：" + "、".join(row["required_by"][:5]))
    if row.get("instructed"):
        yield _loss("dependency", "移除会影响用户指令指定的入口。")
    if row["deployments"] and intent in INTENTS:
        paths = {d["path"] for d in row["deployments"]}
        yield _loss("deployment", f'涉及 {len(row["deployments"])} 条部署登记和 {len(paths)} 个路径，须核对实际指向。')
    if intent not in INTENTS:
        conflict = next((p for p in pairs if p["kind"]=="conflict" and p["evidence"]),None)
        if conflict and intent=="review":
            yield _loss("conflict", conflict["evidence"][0])
        elif advice["risks"]:
            yield _loss("review", advice["risks"][0])
        elif intent == "review":
            yield _loss("review", "当前证据不足以排除独有内容损失。")
        else:
            yield _loss("entry", "本建议保留原件，不改变调用方式。")


def _why(row, intent, advice, pairs, index):
    source = row["upstream"]
    if intent == "archive":
        reason = "上游已撤下该入口，未发现必须保留原名的强引用。"
        if source.get("prior_tree_equal") is True:
            reason += "目录与撤下前一致。"
        if advice["archive_blocked"]:
            return reason + "另有附件，先复核其中的约定和用途，暂缓归档。"
        return reason + "本地仅有主指南，可复核是否仍需要独立入口。"
    if intent == "replace":
        return "上游在同次变更中撤下独立指南并新增主题文件，现行主指南已引用该文件。"
    if intent == "remove":
        return "存在完整同指纹副本，当前未发现该副本的登记部署或 Codex 入口。"
    if intent == "optional":
        return "只有主指南，简介说明主要用于展示或速查，可评估是否仍需独立入口。"
    if intent == "combine":
        for pair in pairs:
            if pair["combination"] and pair["kind"] == "overlap" and pair.get("review_reasons"):
                return pair["review_reasons"][0]
        return "任务和处理步骤存在交集，可评估共用入口并保留各自范围。"
    if intent == "on_demand":
        return "未发现足以替代该入口的完整副本，可在相关任务中启用。"
    if intent == "review":
        for p in pairs:
            if p["kind"]=="conflict":
                uid = p["right"] if p["left"] == row["id"] else p["left"]
                return f'与 {index[uid]["name"]} 的要求或适用条件不同，需先确定例外范围。'
        if pending := pending_dependencies(row):
            return "请先确认仍未核实的依赖，包括 " + "、".join(pending[:3]) + "。"
    if advice["retention"] in ("review", "keep") and advice["reasons"]:
        return advice["reasons"][-1]
    return advice["reasons"][0] if advice["reasons"] else "缺少充分证据，暂不精简。"


def explain(row, pairs, index, proposals, destinations, rep):
    advice = proposals[row["id"]]
    intent = _intent(advice)
    successor = _successor(row, intent, pairs, index, proposals, destinations, rep)
    return dict(intent=intent, why=_why(row, intent, advice, pairs, index), successor=successor,
                losses=list(_losses(row, intent, successor, advice, index, pairs)),
                asset_review=advice["archive_blocked"] or (intent == "replace" and unverified_assets(row)))


def summary(proposals):
    items = [p["assessment"] for p in proposals.values()
             if not p["ignored"] and p["assessment"]["intent"] in INTENTS]
    return dict(total=len(items), intents=dict(Counter(x["intent"] for x in items)),
                asset_review=sum(x["asset_review"] for x in items),
                successors=dict(Counter(x["successor"]["status"] for x in items)))
