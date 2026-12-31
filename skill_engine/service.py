"""One immutable caller identity per service. Refresh the catalog and policy on every request."""
from collections import Counter
from pathlib import Path
import json
import time
import sys
import sqlite3

from .core import Router
from .manager import Manager
from .policy import Policy, agent_id

FIELDS = {
    "route": {"query", "limit", "read", "capabilities", "segmented"},
    "section": {"reference", "part", "capabilities"},
    "search": {"query", "limit"},
    "load": {"name", "file", "lines", "query", "capabilities", "implementation_id"},
    "doctor": set(),
    "sources": {"name"},
}


def validate(action, params):
    if action not in FIELDS or not isinstance(params, dict) or params.keys() - FIELDS[action]:
        raise ValueError("unexpected operation or argument")
    required = {"route": "query", "search": "query", "load": "name"}.get(action)
    if action == "section" and not {"reference","part"} <= params.keys():
        raise ValueError("expected reference and part")
    if required and required not in params:
        raise ValueError("missing " + required)
    for name, value in params.items():
        if name == "capabilities":
            from .variants import validate_caps
            validate_caps(value)
        elif name == "limit":
            if type(value) is not int or not 1 <= value <= 20:
                raise ValueError("limit must be an integer between 1 and 20")
        elif name in ("read", "segmented"):
            if type(value) is not bool:
                raise ValueError(f"{name} must be boolean")
        elif name == "lines" and value is None:
            continue
        elif (not isinstance(value, str) or not value.strip() or len(value) > 8192
              or "\x00" in value):
            raise ValueError("invalid " + name)
        else:
            value.encode("utf-8")


class Service:
    def __init__(self, home: Path, agent="generic", policy=None, hints=None, model=None, cache=None,
                 *, workspace=None, source="cli"):
        self.workspace = workspace
        self.source = source
        self.project = Path.cwd().resolve()
        self.home = home
        self.agent = agent_id(agent)
        self.policy = policy
        self.hints = {}
        if hints is not None:
            self.hints = json.loads(hints.read_text(encoding="utf-8"))
            if not isinstance(self.hints, dict):
                raise ValueError("expected a JSON object for --hints")
        self.index = None
        if model is not None:
            from .semantic import SemanticIndex
            self.index = SemanticIndex(model, cache)
        elif cache is not None:
            raise ValueError("--cache requires --model")

    def call(self, action, params, *, record=True):
        validate(action, params)
        if action == "route" and params.get("segmented"):
            from .hooks import Context
            return self.context_route(params, Context(self, segmented=True), record=record)
        start = time.perf_counter()
        result = self._call(action, params)
        if self.workspace and record:
            if action == "route":
                size = (result.get("document") or {}).get("bytes")
                returned = dict(bytes=size) if size and self.source in ("cli","http","mcp") else None
                self.record_route(result, (time.perf_counter() - start) * 1000, params["query"],
                                  returned=returned)
            elif action == "section":
                from .usage import return_read
                try:
                    return_read(self.workspace.root/"events.sqlite", params["reference"],
                                params["part"], result["bytes"])
                except (OSError, ValueError, sqlite3.Error):
                    # A read-only sandbox still receives its authorized section.
                    pass
        return result

    def context_route(self, params, context, *, record=True):
        """Resolve a context in one tracked route. Reauthorize after applying the allowlist."""
        from .sections import initial, body_of
        validate("route", params)
        start = time.perf_counter()
        query = params["query"]
        options = {k:v for k,v in params.items() if k in ("query","limit","capabilities")}
        result = self._call("route", options)
        if result["decision"] == "select" and context.allow and result["selected"] not in context.allow:
            result = {k:result[k] for k in ("schema","agent","retrieval")}
            result.update(decision="blocked", reason="not_allowed", matches=[])
        result["context"] = ""
        if result["decision"] == "select":
            name = result["selected"]
            if context.mode == "summary":
                context.render(result, name, result["matches"][0]["summary"])
            else:
                check = {"name":result["id"]}
                if result.get("implementation"):
                    check.update(query=query, implementation_id=result["implementation"]["id"])
                    if "capabilities" in options:
                        check["capabilities"] = options["capabilities"]
                loaded = self.call("load", check)
                if (loaded["name"] != name or loaded["mode"] != "on_demand"
                        or loaded.get("origin") != result.get("origin")):
                    raise PermissionError("guide changed between routing and load")
                result["document"] = loaded["document"]
                if context.segmented:
                    meta = {}
                    result["context"] = initial(self, result, query, None, usage=meta, budget=context.budget,
                                                scoped=True, capabilities=options.get("capabilities"))
                    if meta.get("trace"):
                        result["section"] = dict(reference=meta["trace"], count=meta["part_count"],
                                                 initial_parts=meta["initial_parts"])
                    result["truncated"] = False
                    result["skill"] = name
                else:
                    context.render(result, name, body_of(loaded["document"]["content"]))
            if not result["context"]:
                result = {k:result[k] for k in ("schema", "agent", "retrieval")}
                result.update(decision="none", reason="no_content", context="", matches=[])
        if self.workspace and record:
            returned = None
            if result["context"]:
                returned = dict(bytes=len(result["context"].encode()), **result.get("section", {}))
            self.record_route(result, (time.perf_counter()-start)*1000, query, returned=returned)
        result.pop("document", None)
        return result

    def record_route(self, result, elapsed_ms, query, *, usage=None, turn=None, returned=None):
        try:
            return self.workspace.events.add(self.agent, self.source, result, elapsed_ms, query,
                                             usage=usage, turn=turn, returned=returned)
        except (OSError, ValueError, sqlite3.Error):
            print("Skill Engine: local event not recorded", file=sys.stderr)

    def router(self, *, inspect_paused=False):
        """One fresh policy view per decision, including choice and follow-up reads."""
        snapshot = self.workspace.snapshot(self.agent) if self.workspace else None
        if snapshot and not snapshot["enabled"] and not inspect_paused:
            return None
        manager = Manager(self.home)
        policy = Policy(manager, self.agent, self.policy, workspace=self.workspace, project=self.project)
        catalog = policy.catalog
        if snapshot:
            # An explicit policy file remains an upper bound. Never turn a
            # disabled rule from that file into an allowed one.
            for name, mode in snapshot["rules"].items():
                if policy.rules.get(name) != "disabled":
                    policy.rules[name] = mode
        return Router(catalog, policy, self.hints, semantic=self.index)

    def _call(self, action, params):
        header = {"schema": 1, "agent": self.agent,
                  "retrieval": "hybrid" if self.index else "lexical"}
        router = self.router(inspect_paused=action in ("doctor", "sources"))
        if router is None:
            if action in ("load", "section"):
                raise PermissionError("agent paused")
            return {**header, "matches": [], "decision": "blocked", "reason": "agent_paused"}
        policy, catalog = router.state, router.catalog
        manager = policy.manager
        if action == "section":
            from .sections import scoped_section
            return {**header, **scoped_section(self, policy, **params)}
        if action == "doctor":
            from .shared_runtime import host_profile
            states = [policy(s) for s in catalog.skills]
            targets = [t for group in manager.targets.values() for t in group]
            invalid = getattr(manager, "invalid", 0)
            result = dict(skills=len(states), targets=len(targets), host=host_profile(self.agent,self.source),
                          backend=getattr(manager, "backend", "manager"), invalid_entries=invalid,
                          tools=Counter(t.tool for t in targets),
                          modes=Counter(s.mode for s in states),
                          origins=Counter(catalog.origin(s)["kind"] for s in catalog.skills),
                          reasons=Counter(s.reason for s in states),
                          health="check" if invalid or any(s.mode == "unknown" for s in states) else "ok")
        elif action == "sources":
            items = []
            for skill in catalog.skills:
                if params and params["name"] not in (skill.name, skill.id):
                    continue
                state = policy(skill)
                items.append(dict(id=skill.id, name=skill.name, mode=state.mode, reason=state.reason,
                                  deployment=state.deployment, origin=catalog.origin(skill, details=True)))
            result = dict(items=items)
        elif action == "load":
            result = router.load(**params)
        else:
            fn = router.route if action == "route" else router.search
            result = fn(**{"limit": 3, **{k:v for k,v in params.items() if k != "segmented"}})
        return {**header, **result}
