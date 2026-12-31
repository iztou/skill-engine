"""Conservative, read-only resolution of discovery collisions, separate from runtime policy."""
from collections import defaultdict
from pathlib import Path
import json
import os
import re
import stat

from .content_compare import compare
from .manager import MAX_BYTES
from .retrieval import norm
from .source_registry import ERRORS

STABLE = re.compile(r"v?([0-9]{1,9}(?:\.[0-9]{1,9}){1,3})")
TARGET = {"codex": ".codex", "claude_code": ".claude", "deepseek_harness": ".dsh",
          "pi": ".pi", "kimi": ".kimi", "workbuddy": ".workbuddy", "cursor": ".cursor"}


def number(text):
    match = STABLE.fullmatch(text)
    if not match:
        return None
    parts = tuple(map(int, match[1].split(".")))
    return parts + (0,) * (4-len(parts))


def small_file(path):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("unexpected file type")
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("oversized metadata")
    return data.decode("utf-8")


def manifest(path):
    try:
        if path.parent.is_symlink() or not path.is_file() or path.is_symlink():
            return {}
        data = json.loads(small_file(path))
        return data if isinstance(data, dict) else {}
    except ERRORS:
        return {}


def plugin_info(path):
    """A package release is distinct from the version in a skill's own front matter."""
    parts = path.parts
    if "plugins" not in parts:
        return None
    pos = parts.index("plugins")
    if len(parts) <= pos + 2:
        return None
    release = pos + (4 if parts[pos+1] == "cache" else 2)
    if len(parts) <= release:
        return None
    parent = Path(*parts[:release])
    folder = parts[release]
    if not number(folder) and not re.fullmatch(r"\d+\.\d+\.\d+-wb\.[\w.-]+", folder):
        return None
    return (parent, parts[release+1:]), folder, (parent / folder / ".orphaned_at").is_file()


def example_pair(items, *, allow_alias=False):
    """An example manifest and the enclosing app must agree before using layout hints."""
    if len(items) != 2 or any(i["kind"] != "app" for i in items):
        return None
    for sample, main in (items, items[::-1]):
        folder = Path(sample["path"])
        if folder.parts[-4:-1] != ("plugins", "_official", "examples"):
            continue
        root = folder.parents[3]
        base = Path(main["path"])
        if (root.name != "open-design" or root.parent.name != "Resources"
                or base.parent.parent != root or base.parent.name not in ("skills", "design-templates")
                or base.name != folder.name or (not allow_alias and folder.name != sample["name"])
                or sample["name"] != main["name"]):
            continue
        meta = manifest(folder / "open-design.json")
        if (meta.get("name") == "example-" + folder.name
                and meta.get("$schema") == "https://open-design.ai/schemas/plugin.v1.json"):
            return main, sample
    return None


def example_guides_match(main, sample):
    def guide(item):
        text = small_file(Path(item["path"]) / "SKILL.md").replace("\r\n", "\n")
        header, sep, body = text.partition("\n---\n")
        if not sep or not body.strip():
            raise ValueError("empty or invalid guide")
        # Presentation ordering in the gallery has no bearing on the instructions.
        header = re.sub(r"(?m)^ *featured: *\d+ *\n", "", header)
        return header, body
    return guide(main) == guide(sample)


def direct_for(agent, item, roots):
    """Only a direct, named entry counts. A cached plugin does not prove deployment."""
    paths = [Path(a["path"]) for a in item["aliases"]]
    for path in paths:
        if path.name != item["name"]:
            continue
        if path.parent in roots:
            return True
        if agent == "codex" and path.parent.name == ".system" and path.parent.parent in roots:
            return True
    return False


def version_choice(items, plugins):
    # Require identical namespace, package identity, and path within the package.
    if not all(plugins) or len({plugin[0] for plugin in plugins}) != 1:
        return None
    declared = [i["version"] for i in items]
    versions = [number(v) for v in declared]
    releases = [number(plugin[1]) for plugin in plugins]
    if any(declared):
        if not all(versions):
            return None
        ranks, label = versions, "技能版本"
    else:
        ranks, label = releases, "插件目录版本"
    if not all(ranks) or ranks.count(max(ranks)) != 1:
        return None
    idx = ranks.index(max(ranks))
    if plugins[idx][2] or (all(releases) and releases[idx] < max(releases)):
        return None
    return items[idx], "version", f"同一插件同一技能，{label}最高且无并列"


def target_manifest(path, agent):
    """Use the same host's version field on both sides, even across plugin caches."""
    host = TARGET.get(agent)
    if not host or "plugins" not in path.parts:
        return None
    for folder in (path, *path.parents):
        if folder.name == "plugins":
            break
        marker = folder / (host + "-plugin") / "plugin.json"
        if not marker.exists():
            continue
        info = manifest(marker)
        author = info.get("author")
        repository = info.get("repository")
        name = info.get("name")
        version = info.get("version")
        if (not isinstance(author, dict) or not isinstance(author.get("name"), str)
                or not author["name"].strip() or not isinstance(repository, str)
                or not repository.startswith("https://") or not isinstance(name, str)
                or not name.strip() or not isinstance(version, str) or not number(version)):
            return None
        return (repository.rstrip("/"), name, author["name"]), version, folder
    return None


def manifest_choice(items, agent, options):
    if any(i["kind"] != "plugin" for i in items):
        return None
    manifests = [target_manifest(Path(i["path"]), agent) for i in items]
    if not all(manifests) or len({m[0] for m in manifests}) != 1:
        return None
    ranks = [number(m[1]) for m in manifests]
    for option, m in zip(options, manifests):
        option["evidence"] = f"{m[0][2]} · {agent} 插件版本 {m[1]}"
    if ranks.count(max(ranks)) != 1:
        return None
    idx = ranks.index(max(ranks))
    if (manifests[idx][2] / ".orphaned_at").exists():
        return None
    if any(i["version"] for i in items):
        declared = [number(i["version"]) for i in items]
        if not all(declared) or declared[idx] != max(declared):
            return None
    return items[idx], "manifest", "同仓库、作者与插件，目标 Agent 的插件清单版本更高"


def workbuddy_choice(items, plugins):
    """Match the installed application to its own copies, never compare other publishers."""
    bundled = [i for i in items if i["kind"] == "app" and i["provider"] == "WorkBuddy"]
    if len(bundled) != 1:
        return None
    main = bundled[0]
    path = Path(main["path"])
    if "workbuddy-builtin" not in path.parts:
        return None
    info = manifest(path / ".codebuddy-plugin/plugin.json")
    if info.get("name") not in (main["name"], "skill-" + main["name"]) or not info.get("version"):
        return None
    matches = []
    for item, plugin in zip(items, plugins):
        if item is main:
            continue
        if not plugin or plugin[0][0] != Path.home() / ".workbuddy/plugins/cache/workbuddy-builtin" / info["name"]:
            return None
        if not plugin[2]:
            matches.append(item)
    if len(matches) != 1:
        return None
    copy = matches[0]
    meta = manifest(Path(copy["path"]) / ".codebuddy-plugin/plugin.json")
    if (meta.get("name") != info["name"] or meta.get("version") != info["version"]
            or copy["version"] != main["version"] or copy["id"] == main["id"]):
        return None
    if small_file(Path(copy["path"]) / "SKILL.md") != small_file(path / "SKILL.md"):
        return None
    return main, "bundled", "应用内置版与当前缓存的插件标识、版本和正文一致，优先应用目录"


def choose(inventory, group, current, options, package_key, budget):
    """Return the winner, rule, explanation and optional redundant package to fold."""
    if current:
        state = inventory.policy(current)
        origin = inventory.policy.catalog.origin(current, details=True)
        if not state.allowed or origin["kind"] == "conflict":
            return None, "policy", "现有来源受策略限制或路径冲突，需核对", None
        if origin["kind"] == "dynamic":
            for entry in origin["entries"]:
                options.append(dict(id="", path=entry["path"], provider=entry["provider"],
                                    version=entry["version"], role="已登记实现", evidence=entry["variant"]["label"],
                                    selected=False, variant=entry["variant"]))
            return {"path": ""}, "current", "沿用已有多实现组，其他来源不会自动加入", None
        option = next((o for o in options if o["path"] == origin["path"]), None)
        if not option:
            option = dict(id="", path=origin["path"], provider=origin["provider"],
                          version=origin["version"], role="当前生效", evidence="已由引擎管理", selected=False)
            options.append(option)
        fold = None
        if len(group) == 1 and origin["kind"] == "external":
            pair = example_pair([group[0], dict(kind="app", name=current.name, path=origin["path"])])
            if pair and pair[0]["path"] == origin["path"] and example_guides_match(*pair):
                if package_key(pair[0], budget) == package_key(pair[1], budget, ignore_manifest=True):
                    fold = pair[1]
        deployed = state.deployment == "linked"
        reason = "沿用已核验的部署，不重复登记" if deployed else "沿用当前生效来源，避免覆盖已有策略"
        return option, "current", reason, fold
    if len(group) < 2:
        return None, "policy", "另有同名来源受限制，需核对", None
    direct = [i for i in group if direct_for(inventory.agent, i, inventory.policy.catalog.roots)]
    if len(direct) == 1:
        if inventory.agent == "codex" and Path(direct[0]["path"]).parent.name == ".system":
            return direct[0], "system", "Codex 系统目录已有同名技能，保留原入口", None
        return direct[0], "direct", "优先目标 Agent 的本地技能入口", None
    if direct:
        return None, "ambiguous", "目标 Agent 有多个同名入口，需核对", None
    pair = example_pair(group)
    if pair:
        main, sample = pair
        for option in options:
            option["role"] = "正式目录" if option["path"] == main["path"] else "示例目录"
        if not example_guides_match(main, sample):
            return None, "different", "正式目录和示例的说明或指令不同，需核对", None
        a = package_key(main, budget)
        b = package_key(sample, budget, ignore_manifest=True)
        if a == b:
            return main, "equivalent", "指令和配套文件一致，已折叠同应用的示例入口", sample
        return main, "canonical", "同一应用的指令一致，优先正式目录，配套文件仍需区分", None
    plugins = [plugin_info(Path(i["path"])) if i["kind"] == "plugin" else None for i in group]
    for option, info in zip(options, plugins):
        if info:
            option["evidence"] = "插件目录 " + info[1] + (" · 有旧缓存标记" if info[2] else "")
    choice = (manifest_choice(group, inventory.agent, options)
              or version_choice(group, plugins) or workbuddy_choice(group, plugins))
    if choice:
        if choice[1] == "bundled":
            for option in options:
                if option["path"] == choice[0]["path"]:
                    info = manifest(Path(option["path"]) / ".codebuddy-plugin/plugin.json")
                    option["evidence"] = "内置插件 " + str(info.get("version", ""))
        return (*choice, None)
    return None, "ambiguous", "来源不同或缺少可比较的唯一版本，需核对", None


def recommend(inventory, items, known, package_key):
    groups = defaultdict(list)
    for item in items:
        if item["status"] == "review":
            groups[norm(item["name"])].append(item)
    stats = dict(original_review=sum(map(len, groups.values())), original_groups=len(groups),
                 collapsed=0, retained_groups=0, recommended=0, manual_groups=0,
                 content_groups=0, content_recommended=0)
    file_budget = [32000]
    restricted = {norm(i["name"]) for i in items if i["status"] == "blocked"}
    folded = set()
    by_path = {i["path"]: i for i in items}
    budget = [64 * 1024 * 1024]
    inventory.policy.rules.update(inventory.snapshot["rules"])
    for key, group in groups.items():
        options = []
        for item in group:
            path = Path(item["path"])
            role = {"plugin": "插件缓存", "agent": "Agent 目录", "app": "应用内置"}[item["kind"]]
            if direct_for(inventory.agent, item, inventory.policy.catalog.roots):
                role = "目标 Agent 入口"
            elif "examples" in path.parts:
                role = "示例目录"
            options.append(dict(id=item["id"], path=item["path"], provider=item["provider"],
                                version=item["version"], selected=False, role=role,
                                evidence="技能版本 " + item["version"] if item["version"] else "未声明技能版本"))
        try:
            winner, rule, reason, fold = choose(inventory, group, known.get(key), options, package_key, budget)
        except ERRORS:
            winner, rule, reason, fold = None, "unverified", "无法核实完整来源，需核对", None
        analysis = None
        if (not winner and rule in ("ambiguous", "different") and key not in restricted
                and not known.get(key) and 2 <= len(group) <= 24
                and not any(direct_for(inventory.agent, x, inventory.policy.catalog.roots) for x in group)):
            try:
                winner, rule, analysis = compare(group, options, example_pair(group, allow_alias=True), inventory.agent,
                                                 TARGET.get(inventory.agent), small_file, manifest, file_budget)
                reason = analysis["summary"]
                stats["content_groups"] += 1
                stats["content_recommended"] += int(bool(winner))
            except ERRORS:
                rule, reason = "unverified", "无法核实技能内容，需核对"
        selected = winner["path"] if winner else ""
        if fold and selected not in by_path:
            fold = None
        if fold:
            by_path[selected]["aliases"].extend(fold["aliases"])
            folded.add(fold["id"])
            stats["collapsed"] += 1
        for option in options:
            option["selected"] = option["path"] == selected
            if fold and option["id"] == fold["id"]:
                option["id"] = ""
                option["role"] = "已折叠示例"
        decision = dict(rule=rule, reason=reason, choice=selected,
                        confidence="high" if winner else "none", options=options)
        if analysis:
            decision["analysis"] = analysis
        if not winner:
            stats["manual_groups"] += 1
        elif rule in ("current", "system"):
            stats["retained_groups"] += 1
        else:
            stats["recommended"] += 1
        for item in group:
            item.update(decision=decision, reason=reason)
            if rule in ("current", "system"):
                item["status"] = "retained"
            elif winner:
                item["status"] = "recommended" if item["path"] == selected else "alternative"
    stats["resolved_groups"] = len(groups) - stats["manual_groups"]
    return [item for item in items if item["id"] not in folded], stats
