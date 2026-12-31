"""Resolve one intent against a fresh policy. Do not serialize a catalog row into a choice."""
from dataclasses import dataclass
from hashlib import sha256
import re

from . import variants
from .choice_store import DENIED, digest
from .retrieval import norm

_HIDE = re.compile(r"(?i)(?:https?://|file:|[a-z]:[\\/]|(?<!\w)(?:[/~]|\.{1,2}[/\\]))\S+")
_INVALID = re.compile(r"[\x00-\x1f<>`]|[\u202a-\u202e\u2066-\u2069]")


def synopsis(text):
    clean = _INVALID.sub("", _HIDE.sub("", " ".join(str(text).split()))).strip()
    return clean if len(clean) <= 120 else clean[:119].rstrip() + "…"


@dataclass
class Option:
    skill: object
    mode: str
    label: str
    implementation: str
    summary: str
    provider: str
    version: str
    stamp: str
    document: dict | None

    def public(self, ref):
        return dict(skill=self.skill.name, mode=self.mode, label=self.label, summary=self.summary, reference=ref)

    def grant(self, task, slot):
        return dict(task=task, slot=slot, uid=self.skill.id, name=self.skill.name,
                    implementation=self.implementation, stamp=self.stamp, seen=[], parts=[], status="offered")


def describe(router, skill, candidate, *, fetch=False, pin=True):
    catalog = router.catalog
    mode = router.state(skill).mode
    if mode not in ("resident", "on_demand") or skill.name == "skill-discovery":
        raise PermissionError(DENIED)
    if (not skill.name or synopsis(skill.name) != skill.name or len(skill.name) > 120
            or "/" in skill.name or "\\" in skill.name):
        raise PermissionError(DENIED)
    implementation, doc, hint, label, fingerprint = "", None, skill.description, "", ""
    if candidate:
        item, base, fields, entry = candidate
        if entry.get("unavailable"):
            raise PermissionError(DENIED)
        implementation = catalog.implementation_id(candidate)
        label = synopsis(item.variant["label"])
        provider, version = entry["provider"], entry.get("version", "")
        if not label or label != item.variant["label"]:
            raise PermissionError(DENIED)
        hint = fields.get("description") or label
        # A registered digest is already verified by SourceCatalog. Summaries
        # need no guide read or per-query textual cache.
        fingerprint = digest([str(item.path), str(base), item.variant])
        if fetch and mode == "on_demand":
            doc = catalog.read_implementation(candidate, "SKILL.md", None)
    else:
        origin = catalog.origin(skill)
        provider, version = origin["provider"], origin["version"]
        if pin and mode == "on_demand":
            base = catalog.base(skill.id)
            stored = getattr(catalog.manager, "_stamps", {}).get(skill.id)
            if fetch or not stored or skill.id in catalog.selected:
                current = catalog.read(skill.id, "SKILL.md", None)
                stored = sha256(current["content"].encode()).hexdigest()
                if fetch:
                    doc = current
            fingerprint = digest([str(base), stored])
    stamp = digest([skill.id, skill.name, mode, provider, version, implementation, fingerprint])
    return Option(skill, mode, label, implementation, synopsis(hint) or label or skill.name,
                  provider, version, stamp, doc)


def reauthorize(service, grant, capabilities, allow, *, router=None):
    if router is None:
        router = service.router()
    if not router:
        raise PermissionError(DENIED)
    catalog = router.catalog
    sku = next((s for s in catalog.skills if s.id == grant["uid"] and s.name == grant["name"]), None)
    if not sku or (allow and sku.name not in allow) or router.state(sku).mode != "on_demand":
        raise PermissionError(DENIED)
    target = None
    if sku.id in catalog.dynamic:
        target = next((c for c in catalog.dynamic[sku.id]
                       if catalog.implementation_id(c) == grant["implementation"]), None)
        if (not target or target[3].get("unavailable")
                or set(target[0].variant["requires"]) - variants.available(capabilities)):
            raise PermissionError(DENIED)
    elif grant["implementation"]:
        raise PermissionError(DENIED)
    current = describe(router, sku, target, fetch=True)
    if current.stamp != grant["stamp"]:
        raise PermissionError(DENIED)
    return current


def _eligible(router, skill, query, caps, selected):
    group = router.catalog.dynamic.get(skill.id)
    if not group:
        return [None]
    available = []
    verdict = variants.choose([c[3] for c in group], router.catalog.agent, query, caps, eligible=available)
    if verdict["status"] == "unavailable":
        return []
    if selected:
        return [c for c in group if router.catalog.implementation_id(c) == selected]
    return [group[i] for i in available]


def _contenders(evidence):
    from .intent import minimum
    hits, intents = evidence["hits"], evidence["intents"]
    similarities = evidence["similarities"]
    for score, skill in hits:
        if similarities:
            if hits[0][0] - score < 4.5 and similarities[skill.id] >= minimum(skill.name, evidence["query"]):
                yield skill
        elif score == 10000 or norm(skill.name) in intents:
            yield skill


def resolve_task(router, task, caps, allow, can_choose, mode):
    if not task.family:
        return resolve(router, task.text, caps, allow, can_choose, mode)
    catalog = router.catalog
    for skill in catalog.skills:
        if norm(skill.name) != task.family or (allow and skill.name not in allow):
            continue
        state = router.state(skill)
        if not state.allowed:
            return "blocked", "policy", []
        for candidate in catalog.dynamic.get(skill.id, ()):
            if catalog.implementation_id(candidate) != task.implementation:
                continue
            if candidate[3].get("unavailable") or set(candidate[0].variant["requires"]) - variants.available(caps):
                return "blocked", "implementation_unavailable", []
            option = describe(router, skill, candidate, fetch=mode == "guide", pin=mode == "guide")
            return ("resident" if state.mode == "resident" else "select"), "explicit_version", [option]
    return "blocked", "no_authorized_target", []


def resolve(router, query, caps, allow, can_choose, mode):
    """Only consider ties supported by routing evidence. Search hints are not permissions."""
    evidence = {}
    result = router.route(query, limit=1, capabilities=caps, evidence=evidence)
    decision = result["decision"]
    if decision in ("none", "blocked"):
        return decision, result["reason"], []
    if decision == "ambiguous":
        if not can_choose:
            return "none", "cannot_choose", []
        skills = list(_contenders(evidence))
        if result.get("implementation"):
            skills = [evidence["hits"][0][1]]
        if allow and any(skill.name not in allow for skill in skills):
            from .intent import named_alternatives
            if not named_alternatives(evidence["query"], {norm(s.name) for s in skills}):
                return "blocked", "restricted_target", []
    else:
        skills = [next(s for s in router.catalog.skills if s.id == result["id"])]
    options = []
    for skill in skills:
        if (skill.name == "skill-discovery" or (allow and skill.name not in allow)
                or not router.state(skill).allowed):
            continue
        selected = (result.get("implementation") or {}).get("id")
        for target in _eligible(router, skill, query, caps, selected):
            try:
                candidate = describe(router, skill, target, fetch=decision == "select" and mode == "guide",
                                     pin=mode == "guide")
            except (ValueError, OSError, RuntimeError):
                continue
            options.append(candidate)
            if len(options) == 2:
                break
        if len(options) == 2:
            break
    if not options:
        return "blocked", "no_authorized_target", []
    return decision, result["reason"], options
