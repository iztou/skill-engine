"""Per-request source selection. Deployment links are observations, never trust anchors."""
from collections import defaultdict
from pathlib import Path
import hashlib

from .core import Skill
from . import variants
from .manager import read_markdown
from .retrieval import norm
from .source_registry import (ERRORS, Registry, Source, failure_reason, metadata, registered_source)
# Preserve historical import paths for existing adapters.
from .source_registry import (REGISTRY_LIMIT as REGISTRY_LIMIT, parse_registry as parse_registry,
                              absolute as absolute, EGO_LAYOUT as EGO_LAYOUT)

EGO_ROOT = Path("/Applications/ego lite.app/Contents/Frameworks/ego Framework.framework/Versions")
DIRECT = {"deepseek_harness": ".dsh", "zcode": ".zcode", "workbuddy": ".workbuddy",
          "claude_code": ".claude", "kimi": ".kimi", "pi": ".pi/agent"}


def registrations(manager, workspace, agent, project, registry=None):
    from .policy import agent_id
    registry = registry or Registry.read(workspace)
    data = registry.data
    pointer = Path.home() / ".local/share/ego/ego-skills"
    if (data.get("ego_lite", True) and manager.library == Path.home() / ".skills-manager/skills"
            and (pointer.is_symlink() or pointer.exists())):
        yield Source("ego-browser", "ego lite", "external", pointer, EGO_ROOT, "2.3.1", True)
    for index, row in enumerate(data.get("sources", [])):
        if "agents" in row and agent not in {agent_id(a) for a in row["agents"]}:
            continue
        item = registered_source(row, index, workspace.root if workspace else registry.root)
        if item.kind == "project" and (project is None or not project.is_relative_to(item.root)):
            continue
        yield item


class SourceCatalog:
    def __init__(self, manager, agent, roots, tools, workspace=None, project=None, registry=None):
        self.manager, self.tools = manager, tools
        self.composition = getattr(manager, "composition", None)
        self.roots = list(roots)
        if agent in DIRECT:
            self.roots.append(Path.home() / DIRECT[agent] / "skills")
        groups = defaultdict(list)
        for skill in manager.skills:
            groups[norm(skill.name)].append(skill)
        self.entries, self.errors, self.selected, self.observations = {}, {}, {}, {}
        self.versions = set()
        self.dynamic = {}
        self.agent = agent
        extras = defaultdict(list)
        for item in registrations(manager, workspace, agent, project, registry):
            if self.composition and norm(item.name) in self.composition.reserved:
                continue
            extras[norm(item.name)].append(item)
        skills = []
        for key in sorted(groups.keys() | extras.keys()):
            stored, options = groups[key], extras[key]
            skill = stored[0] if stored else Skill("source:" + key, options[0].name)
            uid = skill.id
            if not stored and uid in manager.paths:
                raise ValueError("duplicate source ID")
            entries = self.entries[uid] = [
                dict(kind="managed", provider="Local Directory" if getattr(manager, "backend", "") == "directory" else "Skills Manager", path=str(manager.paths[s.id]),
                     version="", priority=-1, registry_id=None)
                for s in stored]
            if len(stored) > 1:
                self.errors[uid] = "duplicate_name"
            if options:
                candidates = []
                for item in options:
                    entry = dict(kind=item.kind, provider=item.provider, path=str(item.path), version="",
                                 priority=item.priority, registry_id=item.registry_id)
                    entries.append(entry)
                    if item.variant:
                        # The approved intent still belongs to this implementation even
                        # when its upstream disappears. Never rank against unreviewed text.
                        entry["variant"] = {k: item.variant[k] for k in ("label", "intents", "agents", "requires")}
                    try:
                        base, fields = item.verify()
                        entry.update(path=str(base), version=fields.get("version", ""))
                    except ERRORS as exc:
                        if not item.variant:
                            self.errors[uid] = "untrusted_path" if isinstance(exc, ValueError) else "unavailable"
                            continue
                        entry["unavailable"] = failure_reason(exc)
                        base, fields = item.path, {}
                    candidates.append((item, base, fields, entry))
                if any(item.variant for item in options):
                    # Dynamic selection is explicitly opt-in and cannot displace a managed,
                    # project, or statically pinned source, even when priorities differ.
                    if (stored or not 2 <= len(options) <= 24 or not all(item.variant for item in options)
                            or len({s.path for s in options}) != len(options)):
                        self.errors.setdefault(uid, "duplicate_name")
                    elif uid not in self.errors:
                        self.dynamic[uid] = candidates
                        skill = Skill(uid, skill.name, " / ".join(c[0].variant["label"] for c in candidates))
                    skills.append(skill)
                    continue
                preferred = [c for c in candidates if c[0].kind == "project"] or candidates
                highest = max((c[0].priority for c in preferred), default=0)
                preferred = [c for c in preferred if c[0].priority == highest]
                if len(preferred) > 1:
                    self.errors[uid] = "duplicate_name"
                if uid not in self.errors:
                    item, base, fields, entry = self.selected[uid] = preferred[0]
                    skill = Skill(uid, skill.name, fields.get("description") or skill.description, skill.tags)
            skills.append(skill)
        self.skills = tuple(skills)

    def task_intents(self, query):
        return {norm(group[0][0].name) for group in self.dynamic.values()
                if any(variants.mentions(query, phrase) for src, *_ in group
                       for phrase in src.variant["tasks"])}

    @staticmethod
    def implementation_id(candidate):
        item, base, _, _ = candidate
        identity = str(base) + "\0" + item.variant["fingerprint"] + item.variant.get("generation", "")
        return hashlib.sha256(identity.encode()).hexdigest()

    def implementation(self, uid, query, capabilities):
        group = self.dynamic[uid]
        verdict = variants.choose([c[3] for c in group], self.agent, query, capabilities)
        for candidate, option in zip(group, verdict["candidates"]):
            if option["selected"]:
                item, base, _, entry = candidate
                # Keep references pinned across route/load without accepting caller paths.
                identity = self.implementation_id(candidate)
                verdict["id"] = identity
                origin = dict(kind="dynamic", provider=entry["provider"], version=entry["version"],
                              implementation=identity, label=item.variant["label"])
                if item.variant.get("snapshot"):
                    origin["snapshot"] = True
                return verdict, candidate, origin
        return verdict, None, None

    def read_implementation(self, candidate, file, lines):
        item, base, fields, entry = candidate
        if entry.get("unavailable"):
            raise PermissionError("implementation quarantined")
        if item.variant.get("snapshot") and file != "SKILL.md":
            raise PermissionError("a restored guide does not include supporting files")
        if item.verify() != (base, fields):
            raise PermissionError("implementation changed")
        document = read_markdown(base, file, lines, fingerprint=item.variant["fingerprint"])
        if item.verify() != (base, fields):
            raise PermissionError("implementation changed")
        return document

    def base(self, uid):
        if uid in self.errors:
            raise ValueError("unresolved skill")
        if uid in self.selected:
            return self.selected[uid][1]
        return self.manager.base(uid)

    def read(self, uid, file, lines):
        if uid in self.manager.disabled or uid in self.errors:
            raise PermissionError("inactive or unresolved skill")
        if uid not in self.selected:
            return self.manager.read(uid, file, lines)
        item, base, fields, _ = self.selected[uid]
        if item.verify() != (base, fields):
            raise PermissionError("source changed")
        return read_markdown(base, file, lines)

    def observe(self, skill):
        uid = skill.id
        if uid in self.observations:
            return self.observations[uid]
        paths = set()
        names = {skill.name}
        if uid in self.manager.paths:
            names.add(self.manager.paths[uid].name)
        for name in names:
            if name and not name.startswith(".") and Path(name).name == name:
                paths.update(root / name for root in self.roots)
        targets = [t for t in self.manager.targets.get(uid, []) if t.tool in self.tools]
        paths.update(t.path for t in targets if t.path.is_absolute())
        links = []
        reason = self.errors.get(uid)
        if any(t.status != "ok" or t.mode != "symlink" or not t.path.is_absolute()
               or not t.path.is_symlink() for t in targets):
            reason = reason or "unverified"
        try:
            base = None if uid in self.dynamic else self.base(uid)
            md = (base / "SKILL.md").resolve(strict=True) if base else None
            if base and (not md.is_relative_to(base) or not md.is_file()):
                reason = reason or "invalid_source"
        except ERRORS:
            base = None
            reason = reason or "invalid_source"
        for path in sorted(paths):
            try:
                if not (path.is_symlink() or path.exists()):
                    continue
                target = path.resolve()
                links.append(dict(path=str(path), target=str(target)))
                if base != target or not (target / "SKILL.md").is_file():
                    reason = reason or "untrusted_path"
            except ERRORS:
                reason = reason or "unverified"
        deployment = ("unverified" if reason == "unverified" else "collision") if reason else (
            "linked" if links else "unobserved")
        self.observations[uid] = deployment, reason, links
        return self.observations[uid]

    def origin(self, skill, details=False):
        uid = skill.id
        _, error, links = self.observe(skill)
        entries = self.entries[uid]
        if uid in self.dynamic and not error:
            result = dict(kind="dynamic", provider="按任务分流", version="")
            if details:
                result.update(path="", reason="dynamic", links=links, builtin=False,
                              previous_version="", changed=any(e.get("unavailable") for e in entries),
                              entries=[dict(e, selected=False) for e in entries])
            return result
        baseline = ""
        reason = "managed"
        if uid in self.selected:
            item, _, _, active = self.selected[uid]
            reason = "project" if item.kind == "project" else "preferred"
            baseline = item.version
        else:
            active = entries[0]
        if uid in self.manager.paths and (details or active["kind"] == "managed") and uid not in self.versions:
            self.versions.add(uid)
            try:
                entries[0]["version"] = metadata(self.manager.base(uid)).get("version", "")
            except ERRORS:
                pass
        result = (dict(kind="conflict", provider="", version="") if error else
                  {k: active[k] for k in ("kind", "provider", "version")})
        if details:
            result.update(path="" if error else active["path"], reason=error or reason, links=links,
                          builtin=bool(uid in self.selected and self.selected[uid][0].builtin),
                          previous_version=baseline, changed=bool(not error and baseline and baseline != active["version"]),
                          entries=[dict(e, selected=not error and e is active) for e in entries])
        return result
