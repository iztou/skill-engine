"""Explicit v2 offers and version-pinned selections. V1 search/route never issue these grants."""
import re
import sqlite3
import time

from . import choice_store as store, choice_usage
from .choice_context import frame, menu, pages_for, render, size
from .choice_store import DENIED, set_enabled as set_enabled
from .intent import user_text
from .local_ipc import INITIAL_BYTES
from .retrieval import routing_profile
from .semantic import vector_scope
from .service import validate
from .shortlist import reauthorize, resolve_task
from .subtasks import MAX_TASKS, split
from .variants import validate_caps

PART = re.compile(r"start|index|(?:index:)?[1-9][0-9]{0,5}")
READER = "skill_choose"


def _allow(allow):
    if not isinstance(allow, (tuple, list)) or not all(isinstance(x, str) and x.strip() for x in allow):
        raise ValueError("expected an allowlist")
    return tuple(allow)


def _empty(decision, reason):
    return dict(schema=2, decision=decision, reason=reason, groups=[], context="", bytes=0)


def _prepare(task, decision, reason, options, *, prompt, budget, reader, service, can_choose, mode):
    group = dict(id=task, decision=decision, reason=reason, candidates=[], parts=[], limited=False)
    grants = []
    context = ""
    for slot, option in enumerate(options, 1):
        ref = ""
        if can_choose and option.mode == "on_demand":
            ref = store.token()
            grants.append((ref, option.grant(task, slot)))
        group["candidates"].append(option.public(ref))
    if decision == "ambiguous":
        context = menu(group, reader)
    elif decision == "select":
        option = options[0]
        if mode == "summary":
            context = frame(option.skill.name, option.summary)
        else:
            pages = pages_for(option)
            context, parts = render(option, pages, budget, prompt=prompt, semantic=service.index,
                                    reader=reader, reference=grants[0][0] if grants else "")
            group.update(parts=parts, part_count=len(pages), source_bytes=option.document["bytes"],
                         limited=len(parts) < len(pages))
            if grants:
                grants[0][1].update(status="selected" if parts else "pending",
                                    parts=parts, seen=["start"] if parts else [])
    if decision in ("select", "ambiguous") and (not context or size(context) > budget):
        group.update(decision="none", reason="budget", candidates=[], parts=[], limited=True)
        grants, context = [], ""
    group["bytes"] = size(context)
    group["summary_bytes"] = size(context) if mode == "summary" or decision == "ambiguous" else 0
    return group, context, grants


def _batch(router, query, caps, allow, can_choose, mode):
    if router is None:
        return [(query, ("blocked", "agent_paused", []))], 0
    tasks = split(router, query)
    result, seen = [], set()
    for task in tasks[:MAX_TASKS]:
        try:
            kind, reason, options = resolve_task(router, task, caps, allow, can_choose, mode)
        except (OSError, ValueError, RuntimeError):
            kind, reason, options = "blocked", "source_changed", []
        if kind in ("select", "resident"):
            # Repeating a task cannot trigger a second copy of its guide.
            key = (options[0].skill.id, options[0].implementation)
            if key in seen:
                continue
            seen.add(key)
        result.append((task.text, (kind, reason, options)))
    return result or [(query, ("none", "no_match", []))], max(0, len(tasks) - MAX_TASKS)


def offer(service, query, *, can_choose=False, allow=(), capabilities=None, record=True, mode="guide",
          budget=INITIAL_BYTES, reader=READER, turn=None):
    """Negotiate per host. Unknown readers, summary-only hosts and unbound callers get no references."""
    validate("route", {"query":query})
    if capabilities is not None:
        validate_caps(capabilities)
    if (type(can_choose) is not bool or type(budget) is not int or not 512 <= budget <= INITIAL_BYTES
            or mode not in ("guide", "summary")):
        raise ValueError("invalid choice capability, mode or initial byte budget")
    allow = _allow(allow)
    query = user_text(query)
    if not query.strip() or "<skill-engine-context " in query:
        return _empty("none", "skip_input")
    started = time.perf_counter()
    if not store.enabled(service.workspace):
        return _empty("blocked", "protocol_disabled")
    can_choose = bool(can_choose and service.workspace and service.project and mode == "guide")
    with routing_profile("next"), vector_scope():
        router = service.router()
        batch, omitted = _batch(router, query, capabilities, allow, can_choose, mode)
        # Recheck direct deliveries against a second shared snapshot. A revoked
        # sibling cannot veto an otherwise independent target.
        if mode == "guide" and any(row[0] == "select" for _, row in batch):
            current = service.router()
            for index, (text, (kind, reason, options)) in enumerate(batch):
                if kind == "select":
                    try:
                        if current is None:
                            raise PermissionError(DENIED)
                        options[0] = reauthorize(service, options[0].grant("", 0), capabilities, allow, router=current)
                    except (OSError, RuntimeError, ValueError):
                        batch[index] = text, ("blocked", "source_changed", [])
        groups, grants, logs, blocks = [], [], [], []
        remaining = budget
        slots = sum(row[0] in ("select", "ambiguous") for _, row in batch)
        for idx, (text, resolved) in enumerate(batch, 1):
            separator = "\n" if blocks else ""
            share = max(0, remaining // max(1, slots) - size(separator))
            slots -= int(resolved[0] in ("select", "ambiguous"))
            group, block, refs = _prepare(f"t{idx}", *resolved, prompt=text, budget=share, reader=reader,
                                          service=service, can_choose=can_choose, mode=mode)
            if block:
                blocks.append(separator + block)
                group["bytes"] += size(separator)
                if group["summary_bytes"]:
                    group["summary_bytes"] += size(separator)
                remaining -= group["bytes"]
            groups.append(group)
            grants.extend(refs)
            logs.append(choice_usage.metadata(group, resolved[2]))
        context = "".join(blocks)
        if omitted:
            logs[-1]["omitted"] = omitted
    decision = groups[0]["decision"] if len(groups)==1 else "ambiguous"
    reason = groups[0]["reason"] if len(groups)==1 else "independent_tasks"
    result = dict(schema=2, agent=service.agent, decision=decision, reason=reason,
                  retrieval="hybrid" if service.index else "lexical", groups=groups,
                  context=context, bytes=size(context), omitted=omitted)
    event = None
    if record and service.workspace:
        entry = dict(result, _choices=logs)
        if decision in ("select", "resident"):
            entry["selected"] = groups[0]["candidates"][0]["skill"]
        event = service.record_route(entry, (time.perf_counter()-started)*1000, query, turn=turn)
    store.save(service, allow, grants, event)
    return result


def _use(service, reference, part, *, capabilities, allow, can_choose, reader, record, abandon):
    if not can_choose or type(can_choose) is not bool:
        raise PermissionError(DENIED)
    if not isinstance(part, str) or not PART.fullmatch(part):
        raise ValueError("expected start, index, index:N or a positive part number")
    if part == "index:1":
        part = "index"
    allow = _allow(allow)
    if capabilities is not None:
        validate_caps(capabilities)
    with store.locked(service, reference, allow) as (grant, state):
        if not record:
            # Suppress history for this call only. Grant and credit updates still commit.
            state["event"] = None
        if abandon:
            if grant["status"] != "offered":
                raise PermissionError(DENIED)
            grant["status"] = "declined"
            choice_usage.mark(state, grant, "declined")
            return dict(schema=2, status="declined", context="", bytes=0)
        try:
            option = reauthorize(service, grant, capabilities, allow)
        except (OSError, RuntimeError, ValueError):
            grant["status"] = "blocked"
            choice_usage.mark(state, grant, "blocked")
            return None
        response = dict(schema=2, task=grant["task"], skill=option.skill.name, label=option.label,
                        mode=option.mode, parts=[], context="", bytes=0, remaining=state["remaining"])
        if (part in grant["seen"] or (part == "start" and grant["parts"])
                or (part.isdigit() and int(part) in grant["parts"])):
            return dict(response, status="duplicate")
        if grant["status"] == "offered" and part != "start":
            raise PermissionError(DENIED)
        pages = pages_for(option)
        room = min(INITIAL_BYTES, state["remaining"])
        context, parts = render(option, pages, room, part=part, reader=reader, reference=reference)
        if not context:
            choice_usage.mark(state, grant, "budget")
            return dict(response, status="budget")
        grant["seen"].append(part)
        grant["parts"].extend(parts)
        grant["status"] = "selected"
        state["remaining"] -= size(context)
        result = dict(response, status="returned" if parts or part != "start" else "index_only",
                      parts=parts, context=context, bytes=size(context), remaining=state["remaining"],
                      source_bytes=option.document["bytes"], part_count=len(pages))
        choice_usage.mark(state, grant, "selected" if grant["parts"] else "index_only", part=part, result=result)
        return result


def choose(service, reference, part="start", *, capabilities=None, allow=(), can_choose=True,
           record=True, reader=READER):
    """Consume one offered choice or an unread page. No name, path, query or fallback is accepted."""
    try:
        with routing_profile("next"):
            response = _use(service, reference, part, capabilities=capabilities, allow=allow, can_choose=can_choose,
                            reader=reader, record=record, abandon=False)
            if response is None:
                raise PermissionError(DENIED)
            return response
    except (OSError, RuntimeError, sqlite3.Error, ValueError) as exc:
        raise PermissionError(DENIED) from exc


def decline(service, reference, *, allow=(), record=True):
    return _use(service, reference, "start", capabilities=None, allow=allow, can_choose=True,
                reader=READER, record=record, abandon=True)
