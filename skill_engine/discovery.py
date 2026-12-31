"""Bounded, opt-in local inventory. No plugin execution, arbitrary scan roots or writes."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sys
import stat

from . import variants
from .manager import Manager, MAX_BYTES
from .policy import Policy
from .retrieval import norm
from .recommendations import recommend
from .sources import ERRORS, Registry, metadata, registered_source, registrations
from .source_editor import SourceInvalid, explanation, validate_input

LIMIT = 100
MAX_DIRS = 32000
MAX_HITS = 6000
SKIP = {"node_modules", "__pycache__", "bin", "lib", "vendor", "static", "assets", "icons",
        "locales", "dist", "out", "marketplaces", "plugin-directory-cache-v2", "logs", "target"}
PROVIDERS = {"codex": "Codex", "claude": "Claude Code", "agents": "共享技能", "pi": "Pi",
             "dsh": "DeepSeek Harness", "kimi": "Kimi", "workbuddy": "WorkBuddy",
             "deepseek": "DeepSeek", "qwenworkcn": "Qwen Work", "zcode": "ZCode"}
LABELS = {"managed": "已由 Skills Manager 管理", "registered": "目标 Agent 已登记此来源",
          "builtin": "已由内置适配器管理", "ready": "未登记，可加入当前工作区",
          "review": "存在同名来源，请核对版本并只选一份", "blocked": "来源或目标策略不允许导入"}


@dataclass(frozen=True)
class Root:
    path: Path
    kind: str
    provider: str


def roots():
    """Inspect named skill/plugin containers, never recurse through the home directory."""
    home = Path.home().resolve()
    seen = set()

    def container(path, kind, provider):
        if path not in seen and not path.is_symlink() and path.is_dir() and path.resolve() == path:
            seen.add(path)
            yield Root(path, kind, provider[:120])

    def children(path):
        try:
            if not path.is_symlink() and path.is_dir():
                return sorted(p for p in path.iterdir() if not p.is_symlink() and p.is_dir())
        except OSError:
            pass
        return []

    for base in (home, home / ".config", home / ".local/share", home / "Library/Application Support"):
        for folder in children(base):
            if base == home and not folder.name.startswith("."):
                continue
            key = folder.name.lstrip(".")
            if key in ("skills-manager", "Trash", "cache", "git", "ssh", "gnupg"):
                continue
            name = PROVIDERS.get(key, key)
            yield from container(folder / "skills", "agent", name)
            if base == home:
                yield from container(folder / "plugins", "plugin", name)
    for folder, provider in ((".pi/agent", "Pi"), (".codeium/windsurf", "Windsurf"),
                             (".gemini/antigravity", "Antigravity"), (".openclaw/workspace", "OpenClaw")):
        yield from container(home / folder / "skills", "agent", provider)
    if os.environ.get("CODEX_HOME"):
        codex = Path(os.environ["CODEX_HOME"]).expanduser()
        if codex.is_absolute() and codex.is_relative_to(home):
            yield from container(codex / "skills", "agent", "Codex")
            yield from container(codex / "plugins", "plugin", "Codex")
    apps = [home / "Applications"]
    # An isolated HOME is also an isolated application inventory.
    if sys.platform == "darwin":
        import pwd
        if home == Path(pwd.getpwuid(os.getuid()).pw_dir).resolve():
            apps.append(Path("/Applications"))
    for base in apps:
        for app in children(base):
            if app.suffix == ".app":
                yield from container(app / "Contents/Resources", "app", app.stem)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def document_key(base):
    """Bind approval to the complete Markdown guide."""
    path = base / "SKILL.md"
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("invalid source document")
    with os.fdopen(os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("invalid source document")
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise SourceInvalid("SKILL.md 超过单次读取上限 96 KiB")
    data.decode("utf-8")
    return hashlib.sha256(data).hexdigest()


def package_key(item, budget, *, ignore_manifest=False):
    """Only compare extra files for identical guides. Any uncertainty keeps copies separate."""
    base = Path(item["path"])
    pending, files = [base], []
    remaining = 4 * 1024 * 1024
    try:
        while pending:
            directory = pending.pop()
            with os.scandir(directory) as entries:
                for entry in entries:
                    path = Path(entry.path)
                    if ignore_manifest and path == base / "open-design.json":
                        continue
                    if path == base / "SKILL.md" or entry.name == ".DS_Store":
                        continue
                    if (len(files) >= 256 or entry.name.startswith(".") or entry.is_symlink()
                            or entry.name in {"node_modules", "vendor", "__pycache__"}
                            or len(path.relative_to(base).parts) > 8):
                        return str(base)
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(path)
                        mark = "directory"
                    else:
                        info = entry.stat(follow_symlinks=False)
                        if not stat.S_ISREG(info.st_mode) or info.st_size > min(remaining, budget[0]):
                            return str(base)
                        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
                        with os.fdopen(os.open(path, flags), "rb") as stream:
                            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                                return str(base)
                            data = stream.read(info.st_size + 1)
                        if len(data) != info.st_size:
                            return str(base)
                        budget[0] -= len(data)
                        remaining -= len(data)
                        mark = hashlib.sha256(data).hexdigest()
                    files.append((str(path.relative_to(base)), mark))
    except ERRORS:
        return str(base)
    return digest(sorted(files))


def as_row(item, agent, priority):
    return validate_input(dict(name=item["name"], kind="external", provider=item["provider"],
                               path=item["path"], root=item["path"], version=item["version"],
                               agents=[agent], priority=priority))


class Inventory:
    def __init__(self, service, agent):
        self.agent = agent
        self.manager = Manager(service.home)
        self.registry = Registry.read(service.workspace)
        self.project = service.project
        self.snapshot = service.workspace.snapshot(agent)
        self.policy = Policy(self.manager, agent, registry=self.registry, project=self.project)
        self.locations = defaultdict(list)
        self.known = {}
        self.warnings = set()
        self.directories = self.found = self.containers = 0

    def add(self, base, path, kind, provider):
        if self.found >= MAX_HITS:
            self.warnings.add("已达到入口数量上限，扫描结果可能不完整。")
            return
        alias = dict(path=str(path), provider=provider, kind=kind)
        if alias not in self.locations[base]:
            self.locations[base].append(alias)
            self.found += 1

    def walk(self, root):
        pending = [(root.path, 0)]
        while pending and self.found < MAX_HITS:
            directory, depth = pending.pop()
            if self.directories >= MAX_DIRS:
                self.warnings.add("已达到扫描目录上限，结果可能不完整。")
                return
            self.directories += 1
            try:
                with os.scandir(directory) as contents:
                    entries = sorted(contents, key=lambda x: x.name)
                if any(x.name == "SKILL.md" for x in entries):
                    label = root.provider
                    if root.kind == "plugin":
                        parts = directory.relative_to(root.path).parts
                        if len(parts) >= 4 and parts[0] == "cache":
                            label = (label + " · " + parts[2])[:120]
                    self.add(directory, directory, root.kind, label)
                    continue
                if depth >= (4 if root.kind == "agent" else 8):
                    continue
                for child in reversed(entries):
                    name = child.name
                    if ((name.startswith(".") and name not in {".system", ".curated", ".claude", ".codex"})
                            or (name in SKIP and not (root.kind == "plugin" and depth == 1
                                                     and directory.name == "cache"))
                            or name.endswith((".lproj", ".app", ".framework", ".bundle"))):
                        continue
                    if child.is_symlink():
                        # Collect only direct skill links. An alias is never a new scan root.
                        if root.kind == "agent" and depth == 0 and not name.endswith(".md"):
                            link = Path(child.path)
                            try:
                                target = link.resolve(strict=True)
                            except ERRORS:
                                target = link
                            self.add(target, link, root.kind, root.provider)
                    elif child.is_dir(follow_symlinks=False):
                        pending.append((Path(child.path), depth + 1))
            except OSError:
                self.warnings.add(f"部分目录不可读，已跳过（{root.provider}）。")

    def collect(self):
        for skill in self.manager.skills:
            try:
                self.known[self.manager.base(skill.id)] = "managed"
            except ERRORS:
                continue
        for source in registrations(self.manager, None, self.agent, self.project, self.registry):
            try:
                base, _ = source.verify()
                self.known[base] = "builtin" if source.builtin else "registered"
                if source.builtin:
                    self.add(base, source.path, "app", source.provider)
            except ERRORS:
                continue
        for root in roots():
            if self.found >= MAX_HITS:
                self.warnings.add("已达到入口数量上限，扫描结果可能不完整。")
                break
            self.containers += 1
            self.walk(root)

    def candidate(self, base, aliases):
        aliases.sort(key=lambda a: (a["kind"] != "app", a["path"] != str(base), a["path"]))
        primary = aliases[0]
        item = dict(name=base.name, path=str(base), version="", kind=primary["kind"],
                    provider=primary["provider"], aliases=aliases, status="", reason="")
        try:
            if base not in self.known and not any(a["path"] == str(base) for a in aliases):
                raise SourceInvalid("链接指向扫描范围外的目录，需手动核验")
            if base.is_symlink() or base.resolve(strict=True) != base:
                raise SourceInvalid("链接失效或无法核验")
            signature = document_key(base)
            fields = metadata(base)
            name = fields.get("name")
            if not name:
                raise SourceInvalid("SKILL.md 缺少可识别的 name")
            item.update(name=name, version=fields.get("version", ""))
            registered_source(as_row(item, self.agent, 0), 0)
            item["status"] = self.known.get(base, "")
            item["id"] = digest([str(base), signature])
            return item, signature
        except ERRORS as exc:
            item.update(status="invalid", reason=str(exc) if isinstance(exc, SourceInvalid) else explanation(exc),
                        id=digest([str(base), "invalid"]))
            return item, str(base)

    def scan(self):
        self.collect()
        catalog = self.policy.catalog
        known = {norm(s.name): s for s in catalog.skills}
        groups = defaultdict(list)
        for base, aliases in self.locations.items():
            item, key = self.candidate(base, aliases)
            if self.manager.composition and norm(item["name"]) in self.manager.composition.reserved:
                continue
            groups[key].append(item)
        packages = defaultdict(list)
        budget = [64 * 1024 * 1024]
        for guide, group in groups.items():
            for item in group:
                extra = package_key(item, budget) if len(group) > 1 else ""
                packages[guide, extra].append(item)
        items = []
        for group in packages.values():
            # Preserve the registered path when an identical loose copy also exists.
            def preference(item):
                deployed = any(Path(a["path"]).parent in catalog.roots for a in item["aliases"])
                return not item["status"], not deployed, item["kind"] != "app", item["path"]
            group.sort(key=preference)
            item = group[0]
            for other in group[1:]:
                item["aliases"].extend(other["aliases"])
            items.append(item)
        counts = Counter(norm(i["name"]) for i in items if i["status"] != "invalid")
        for item in items:
            key = norm(item["name"])
            skill = known.get(key)
            if not item["status"]:
                off = False
                for target, enabled in self.policy.switches or ():
                    if target in (item["name"], Path(item["path"]) / "SKILL.md"):
                        off = not enabled
                inactive = (key == "skill-discovery" or self.snapshot["rules"].get(key) == "disabled"
                            or (skill and skill.id in self.manager.disabled)
                            or self.policy.switches is None
                            or (off and self.snapshot["rules"].get(key) != "on_demand"))
                if inactive:
                    item["status"] = "blocked"
                elif skill or counts[key] > 1:
                    item["status"] = "review"
                else:
                    item["status"] = "ready"
            if not item["reason"]:
                item["reason"] = LABELS[item["status"]]
        items, decisions = recommend(self, items, known, package_key)
        order = ("ready", "recommended", "review", "alternative", "retained",
                 "registered", "builtin", "managed", "blocked", "invalid")
        items.sort(key=lambda i: (order.index(i["status"]), norm(i["name"]), i["path"]))
        stats = dict(roots=self.containers, found=self.found, merged=self.found-len(items), unique=len(items),
                     ready=sum(i["status"] == "ready" for i in items),
                     review=sum(i["status"] == "review" for i in items))
        stats.update(decisions)
        variants.discover(items, stats)
        stats["skipped"] = len(items) - stats["ready"] - stats["review"] - stats["recommended"]
        return dict(agent=self.agent, revision=digest([self.agent, self.registry.revision, self.snapshot, items]),
                    items=items, stats=stats, warnings=sorted(self.warnings), limit=LIMIT)


def prepare(service, payload):
    """Rebuild candidates at both steps. Browser supplies opaque IDs, never paths."""
    from .source_editor import serialize
    from .workspace import Conflict

    agent = payload["agent"]
    if not isinstance(agent, str) or agent not in service.workspace.agents():
        raise SourceInvalid("请选择已存在的目标 Agent。")
    if set(payload) == {"agent"}:
        return Inventory(service, agent).scan()
    priority, ids = payload["priority"], payload["ids"]
    dynamic = payload.get("dynamic", False)
    if (type(priority) is not int or not 0 <= priority <= 999 or not isinstance(ids, list)
            or not 1 <= len(ids) <= LIMIT or not all(isinstance(uid, str) for uid in ids)
            or len(set(ids)) != len(ids)):
        raise SourceInvalid(f"一次请选择 1 至 {LIMIT} 个不同的来源，优先级为 0 至 999 的整数。")
    inventory = Inventory(service, agent)
    scan = inventory.scan()
    if scan["revision"] != payload["revision"]:
        raise Conflict("stale inventory")
    selected = set(ids)
    items = [i for i in scan["items"] if i["id"] in selected]
    if len(items) != len(ids) or any(i["status"] not in {"ready", "review", "recommended", "alternative"} for i in items):
        raise SourceInvalid("包含已登记、无法核实或未发现的来源，请重新选择。")
    if dynamic:
        decision = items[0].get("decision", {})
        options = {o["id"]: o["variant"] for o in decision.get("options", []) if "variant" in o}
        if not decision.get("dynamic") or selected != options.keys():
            raise SourceInvalid("仅可一次登记一个完整的多实现组。")
    elif len({norm(i["name"]) for i in items}) != len(items):
        raise SourceInvalid("同名技能只能选择一个来源。")

    previous = inventory.registry
    rows = list(previous.data.get("sources", []))
    index = len(rows)
    for item in items:
        row = as_row(item, agent, priority)
        rows.append(variants.register(row, options[item["id"]]) if dynamic else row)
    raw = serialize(previous, rows, index, "add")
    proposed = Registry(raw, dict(previous.data, sources=rows))
    policy = Policy(inventory.manager, agent, registry=proposed, project=service.project)
    policy.rules.update(inventory.snapshot["rules"])
    catalog = policy.catalog
    skills = {norm(s.name): s for s in catalog.skills}
    existing = {norm(s.name): s for s in inventory.policy.catalog.skills}
    effects, warnings, entries = [], [], []
    for offset, item in enumerate(items):
        name = item["name"]
        if item["status"] == "alternative":
            warnings.append(f"{name} 选择了备选目录，请确认要跳过推荐来源。")
        key = norm(name)
        skill = skills[key]
        state = policy(skill)
        origin = catalog.origin(skill, details=True)
        if origin["reason"] == "duplicate_name":
            raise SourceInvalid(f"{name} 的最高优先级并列，请调整优先级或取消选择。")
        if not state.allowed or origin["kind"] == "conflict":
            raise SourceInvalid(f"{name} 的策略或部署路径不允许本次登记，请取消选择并核对详情。")
        if key in existing:
            old = inventory.policy.catalog.origin(existing[key])
            effects.append(f"{name}　{old['provider'] or '冲突'} → {origin['provider']}")
        active = catalog.selected.get(skill.id)
        if dynamic:
            if skill.id not in catalog.dynamic or key in existing:
                raise SourceInvalid("存在已登记来源，不能自动转换为多实现组。")
            if not effects:
                effects.append(f"{agent} · {name} 按任务分流，共 {len(items)} 个实现。匹配不唯一时不加载。")
        elif not active or active[0].registry_id != index + offset:
            warnings.append(f"{name} 将作为候选，当前仍使用 {origin['provider']}。")
        elif origin["path"] != item["path"] or origin["version"] != item["version"]:
            raise Conflict("source moved")
        if digest([item["path"], document_key(Path(item["path"]))]) != item["id"]:
            raise Conflict("source changed during scan")
        entries.append(dict(name=name, provider=item["provider"], path=item["path"],
                            version=item["version"], priority=priority))
        if dynamic:
            entries[-1]["variant"] = options[item["id"]]
    if not inventory.snapshot["enabled"]:
        warnings.append("当前 Agent 已暂停，登记不会自动恢复路由。")
    if any(i["kind"] == "plugin" for i in items):
        warnings.append("插件缓存不代表插件已启用。登记不会安装或启用依赖。")
    if dynamic:
        warnings.append("同名实现按组管理。优先级不用于组内选择。正文变化后需重新核对。")
    return previous, raw, dict(entries=entries, effects=effects, warnings=warnings)


def trial(service, payload):
    """Simulate one group. No registry writes, event log or execution."""
    from .service import validate
    request = {key: payload[key] for key in ("query", "capabilities") if key in payload}
    validate("route", request)
    _, _, preview = prepare(service, dict(agent=payload["agent"], ids=payload["ids"],
                                        revision=payload["revision"], dynamic=True, priority=0))
    if not service.workspace.snapshot(payload["agent"])["enabled"]:
        raise SourceInvalid("当前 Agent 已暂停。")
    verdict = variants.choose(preview["entries"], payload["agent"], **request)
    return {"implementation": verdict}
