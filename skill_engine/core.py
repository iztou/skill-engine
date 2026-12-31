"""Pure routing decisions over an immutable catalog snapshot and caller policy."""
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from .retrieval import experimental, formatting_only, named_intents, norm, positive_request, profile, query_parts, score, text_only
from .semantic import vector_scope


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    description: str = ""
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class State:
    mode: str = "on_demand"
    reason: str = "library"
    deployment: str = "unknown"

    @property
    def allowed(self):
        return self.mode in ("on_demand", "resident")


class Catalog(Protocol):
    skills: tuple[Skill, ...]

    def read(self, uid: str, file: str, lines: str | None) -> dict: ...


def key(text, *, task=False):
    q = norm(text)
    if not (task and profile() == "next" and q.startswith("$") and " " in q):
        q = q.lstrip("$").strip()
    if not q or len(q) > 8192:
        raise ValueError("query must contain 1 to 8192 characters")
    return q


class Router:
    def __init__(self, catalog: Catalog, state: Callable[[Skill], State] = lambda _: State(),
                 hints: dict[str, list[str]] | None = None, *, semantic=None):
        self.catalog = getattr(state, "catalog", catalog)
        self.composition = getattr(self.catalog, "composition", None)
        self.state = state
        self.semantic = semantic
        self.hints = {}
        for name, phrases in (hints or {}).items():
            if not isinstance(phrases, list) or not phrases or not all(
                isinstance(p, str) and len(norm(p)) >= 2 for p in phrases
            ):
                raise ValueError("expected non-empty lists of phrases (minimum two characters)")
            self.hints[norm(name)] = tuple(norm(p) for p in phrases)

    def _origin(self, skill):
        if hasattr(self.catalog, "origin"):
            return {"origin": self.catalog.origin(skill)}
        return {}

    def _targets(self, q):
        """One rule pass for both subtask discovery and final ranking. No policy filtering here."""
        tokens, intents = query_parts(q)
        hinted = {name for name, phrases in self.hints.items() if any(phrase in q for phrase in phrases)}
        intents.update(hinted)
        if getattr(self.catalog, "dynamic", None):
            intents.update(self.catalog.task_intents(q))
            intents.update(named_intents((s for s in self.catalog.skills if s.id in self.catalog.dynamic), q))
            # Debugging a specific MCP server is one task. Preserve independent debugging requests.
            if "mcp-builder" in intents and "systematic-debugging" in intents:
                remainder = "".join(q.split()).replace("调试mcp服务", "")
                if "systematic-debugging" not in query_parts(remainder)[1]:
                    intents.discard("systematic-debugging")
        if experimental():
            known = {norm(s.name) for s in self.catalog.skills}
            if self.composition and self.composition.active:
                # Preserve existing role narrowing. These labels remain evidence
                # only and never become selectable catalog rows.
                known.update(self.composition.members)
            intents.intersection_update(known)
        if profile() == "next":
            from .intent import targets
            # An operator's explicit cue must survive general topic narrowing.
            intents = targets(q, tokens, intents, self.catalog.skills) | (hinted & intents)
        elif not intents:
            intents = named_intents(self.catalog.skills, q)
        if self.composition:
            intents = self.composition.intents(q, intents)
        if profile() == "next" and not intents and getattr(self.semantic, "action_scores", None):
            from .subtasks import inferred_intent
            intents = inferred_intent(self.semantic, q, self.catalog.skills)
        return tokens, intents

    def _rank(self, query):
        q = key(query, task=True)
        if self.composition:
            if q in self.composition.blocked:
                return [], set(), {}
            q = self.composition.canonical(q)
        tokens, intents = self._targets(q)
        hits = []
        for skill in self.catalog.skills:
            points = score(skill, q, tokens, intents)
            if points and (points == 10000 or skill.name != "skill-discovery"):
                hits.append((points, skill))
        hits.sort(key=lambda p: (-p[0], p[1].name, p[1].id))
        if hits and hits[0][0] == 10000:
            hits = [p for p in hits if p[0] == 10000]
        # Exact names and known intent rules retain priority, including refusals.
        if self.semantic and not intents and (not hits or hits[0][0] < 10000):
            skills = [s for s in self.catalog.skills if s.name != "skill-discovery"]
            similarities = self.semantic.similarities(skills, q)
            lexical = {s.id: points for points, s in hits}
            hits = []
            for skill in skills:
                cosine = similarities[skill.id]
                bonus = min(0.05, lexical.get(skill.id, 0) * 0.003)
                if cosine >= 0.30 or bonus:
                    hits.append((round((cosine + bonus) * 100, 4), skill))
            hits.sort(key=lambda p: (-p[0], p[1].name, p[1].id))
            return hits, intents, similarities
        return hits, intents, {}

    def _candidates(self, hits, limit, similarities):
        result = []
        for points, skill in hits:
            s = self.state(skill)
            if not s.allowed:
                continue
            result.append(dict(id=skill.id, name=skill.name, mode=s.mode,
                               deployment=s.deployment, reason=s.reason, score=points,
                               summary=" ".join(skill.description.split())[:170], **self._origin(skill)))
            if similarities:
                result[-1]["similarity"] = similarities[skill.id]
            if len(result) == limit:
                break
        return result

    def search(self, query, limit=5):
        hits, _, similarities = self._rank(query)
        matches = self._candidates(hits, limit, similarities)
        if self.composition:
            for match in matches:
                match.update(self.composition.info(match["id"], norm(query)))
        return {"matches": matches}

    def _protected_task(self, query, top, capabilities):
        """A secondary intent signal can veto an unrelated semantic delivery, never promote it."""
        from .candidate import match
        protected = match(query, "".join(query.split()), set())
        for skill in self.catalog.skills:
            if skill.id == top.id or norm(skill.name) not in protected:
                continue
            if not self.state(skill).allowed:
                return True
            if skill.id in getattr(self.catalog, "dynamic", {}):
                verdict, _, _ = self.catalog.implementation(skill.id, query, capabilities)
                if verdict["status"] == "unavailable":
                    return True
        return False

    def _restricted(self, query, intents, hits, similarities, capabilities, vote):
        """Guard an unresolved target before dropping unavailable rows from a menu.

        Only an explicit choice between named alternatives permits offering the
        other one. A close semantic score is never such a choice.
        """
        from .intent import named_alternatives, minimum, requested_names, secondary_roles
        if hits and hits[0][0] == 10000:
            return False  # exact ID/name goes through its own state check below
        if "skill-discovery" in intents:
            return True  # discovery itself must never recurse
        if len(intents) > 1 and named_alternatives(query, intents):
            return False
        # A family can have weak catalog coverage precisely because its source
        # vanished. Inspect the independent signal before selecting a neighbor.
        if (vote and not ("$" in query and requested_names(query, intents))
                and not any(n in query and "-" in n for n in intents)):
            contenders = secondary_roles(query, intents, vote, semantic_only=bool(similarities))
            for skill in self.catalog.skills:
                if norm(skill.name) not in contenders:
                    continue
                if not self.state(skill).allowed:
                    return True
                if skill.id in getattr(self.catalog, "dynamic", {}):
                    status, _, _ = self.catalog.implementation(skill.id, query, capabilities)
                    if status["status"] == "unavailable":
                        return True
        if similarities:
            relevant = (s for points, s in hits if hits[0][0] - points < 4.5
                        and similarities[s.id] >= minimum(s.name, query))
        elif len(intents) > 1:
            relevant = (s for _, s in hits if norm(s.name) in intents)
        else:
            return False
        for skill in relevant:
            if not self.state(skill).allowed:
                return True
            if skill.id in getattr(self.catalog, "dynamic", {}):
                verdict, _, _ = self.catalog.implementation(skill.id, query, capabilities)
                if verdict["status"] == "unavailable":
                    return True
        return False

    @vector_scope()
    def route(self, query, read=False, limit=3, capabilities=None, *, evidence=None):
        if profile() == "next":
            from .intent import user_text
            query = user_text(query)
            if not query.strip():
                return dict(decision="none", reason="control_event", matches=[])
            if evidence is None:
                from .subtasks import split
                if len(split(self, query)) > 1:
                    # V1 requests remain one-decision calls. No grant, body or implicit second action.
                    return dict(decision="ambiguous", reason="independent_tasks", matches=[])
        q = key(query, task=True)
        if self.composition and q in self.composition.blocked:
            return dict(decision="blocked", reason="composition_private", matches=[])
        if not any(q in (norm(s.name), norm(s.id)) for s in self.catalog.skills):
            positive = positive_request(q)
            if not positive:
                return dict(decision="none", reason="negated", matches=[])
            if text_only(positive):
                return dict(decision="none", reason="translation", matches=[])
            if formatting_only(positive) and not (self.composition and self.composition.ranked_audit(positive)):
                # A small proofreading edit typically needs no skill. Preserve
                # an explicit denial of the requested operation, never route
                # on the material being edited.
                if profile() == "next":
                    from .intent import evidence as named_evidence
                    if "editor" in named_evidence(positive) and any(
                        s.name == "editor" and not self.state(s).allowed for s in self.catalog.skills
                    ):
                        return dict(decision="blocked", reason="restricted_target", matches=[])
                return dict(decision="none", reason="formatting", matches=[])
            q = positive
        hits, intents, similarities = self._rank(q)
        if profile() == "next":
            from .task_model import assess, NATIVE, unsupported
            vote = assess(self.semantic, q) if not hits or hits[0][0] != 10000 else None
            if self._restricted(q, intents, hits, similarities, capabilities, vote):
                return dict(decision="blocked", reason="restricted_target", matches=[])
            if similarities and hits and vote and unsupported(
                self.semantic, q, vote, norm(hits[0][1].name), self.catalog.skills
            ):
                return dict(decision="none", reason="weak_semantic", matches=[])
        if evidence is not None:
            evidence.update(query=q, hits=hits, intents=intents, similarities=similarities)
        if not hits:
            return dict(decision="none", reason="no_match", matches=[])
        points, top = hits[0]
        exact = points == 10000
        second = hits[1][0] if len(hits) > 1 else 0
        if similarities:
            minimum_score = 0.48
            if profile() == "next":
                from .intent import minimum
                minimum_score = minimum(top.name, q)
            if similarities[top.id] < minimum_score:
                return dict(decision="none", reason="weak_semantic",
                            matches=self._candidates(hits, limit, similarities))
            if points - second < 4.5:
                return dict(decision="ambiguous", reason="close_semantic",
                            matches=self._candidates(hits, limit, similarities))
            if self._protected_task(q, top, capabilities):
                return dict(decision="blocked", reason="semantic_policy_conflict", matches=[])
        elif not exact and norm(top.name) not in intents:
            # Partial textual overlap is a search hint, never enough to inject.
            return dict(decision="none", reason="weak_match", matches=self._candidates(hits, limit, similarities))
        elif (not exact and (len(intents) > 1 or points - second < 50)) or second == 10000:
            return dict(decision="ambiguous", reason="multiple_candidates",
                        matches=self._candidates(hits, limit, similarities))
        s = self.state(top)
        if not s.allowed:
            return dict(decision="blocked", reason=s.reason, matches=[])
        if top.name == "skill-discovery":
            return dict(decision="blocked", reason="self_reference", matches=[])
        if (profile() == "next" and not exact and not similarities and vote
                and vote.name == NATIVE and vote.score >= .30 and vote.gap >= .08
                and top.id not in getattr(self.catalog, "dynamic", {})
                and norm(top.name) not in q and not any(t in q for t in self.hints.get(norm(top.name), ()))):
            # Only abstain on a weak topical hit. Never promote the runner-up,
            # hide a denied role, or interfere with implementation selection.
            from .relations import incidental_question
            if incidental_question(q):
                return dict(decision="none", reason="weak_semantic", matches=[])
        result = dict(decision="resident" if s.mode == "resident" else "select",
                      reason="exact" if exact else ("semantic" if similarities else "intent"), selected=top.name,
                      id=top.id, **self._origin(top), matches=self._candidates(hits, limit, similarities))
        if self.composition:
            result.update(self.composition.info(top.id, q))
        if top.id in getattr(self.catalog, "dynamic", {}):
            verdict, candidate, origin = self.catalog.implementation(top.id, query, capabilities)
            if candidate is None:
                unavailable = verdict["status"] == "unavailable"
                if profile() == "next" and unavailable:
                    return dict(decision="blocked", reason="implementation_" + verdict.get("failure", "unavailable"),
                                matches=[])
                return dict(decision="blocked" if unavailable else "ambiguous",
                            reason="implementation_" + verdict.get("failure", verdict["status"]), implementation=verdict,
                            matches=result["matches"])
            result.update(origin=origin, implementation=verdict)
            result["matches"][0].update(origin=origin, summary=candidate[2].get("description", "")[:170])
            if read and s.mode == "on_demand":
                result["document"] = self.catalog.read_implementation(candidate, "SKILL.md", None)
        elif read and s.mode == "on_demand":
            result["document"] = self.catalog.read(top.id, "SKILL.md", None)
        return result

    def load(self, name, file="SKILL.md", lines=None, query=None, capabilities=None, implementation_id=None):
        q = key(name)
        if self.composition:
            if q in self.composition.blocked:
                raise PermissionError("private composition entry")
            q = self.composition.canonical(q)
        found = [s for s in self.catalog.skills if q in (norm(s.name), norm(s.id))]
        if len(found) != 1:
            raise ValueError("expected one exact name or ID")
        skill = found[0]
        s = self.state(skill)
        if not s.allowed or skill.name == "skill-discovery":
            raise PermissionError("read blocked: " + (s.reason if not s.allowed else "self_reference"))
        if skill.id in getattr(self.catalog, "dynamic", {}):
            verdict, candidate, origin = self.catalog.implementation(skill.id, query or name, capabilities)
            if candidate is None or (implementation_id and verdict["id"] != implementation_id):
                raise PermissionError("implementation ambiguous, unavailable or changed")
            return dict(id=skill.id, name=skill.name, mode=s.mode, origin=origin,
                        implementation=verdict, document=self.catalog.read_implementation(candidate, file, lines))
        if implementation_id:
            raise PermissionError("implementation changed")
        info = self.composition.info(skill.id, key(name) + " " + norm(query or ""), file) if self.composition else {}
        return dict(id=skill.id, name=skill.name, mode=s.mode, **self._origin(skill),
                    **info, document=self.catalog.read(skill.id, file, lines))
