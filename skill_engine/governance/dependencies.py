"""Read-only dependency evidence. Never execute commands or resolve paths from prose."""
from collections import defaultdict
from pathlib import PurePosixPath
import os
import re
import stat

from ..sections import FENCE, HEADING, body_of, split_guide


# A link to a same-named template is not a reference to a separate skill.
_SIBLING = re.compile(r"(?<![\w./-])\.\./([\w.-]+)/([\w./-]+)")
_FILE = re.compile(
    r"(?<![\w/.-])(?P<path>(?:(?:\$\{?[\w]+\}?|<[A-Z_]+>|~)/|(?:\.\./){2,}|\./)?"
    r"(?:scripts|references?|rules|assets|templates)/[\w./-]+)")
_LINK = re.compile(r"\]\((?:\./)?([\w./-]+\.(?:md|mjs|py|sh|ts|js|json|yaml|yml))(?:#[^)]*)?\)", re.I)
_FORWARD = re.compile(r"""(?:import|from|require\(|source|exec|include)\s*['"]?(\.\./[\w./-]+)""")
_OPTIONAL = re.compile(r"\b(?:optionally|optional|if available|if installed|if needed|may use)\b|可选|如有|按需", re.I)
_EXAMPLE = re.compile(r"\b(?:examples?|samples?)(?![\w-])|\be\.g\.|示例|样例|例如|比如", re.I)
_NEGATED = re.compile(r"\b(?:do not|never|avoid|must not)\s+(?:use|load|run|invoke)|禁止调用|不要使用", re.I)
_REQUIRED = re.compile(
    r"(?:\brequired (?:sub-)?skill|必需技能)[：:* `]+(?:[\w-]+:)?([\w]+(?:-[\w]+)+)", re.I)
_COMMAND = re.compile(
    r"(?:\b(?:use|invoke|load|read|run|call|requires?|depends on|pairs with|follow|skill|skills)"
    r"""(?: the)?|读取|调用|使用|先用|依赖|技能|加载)[\s:*`'"/]*(?:[\w-]+:)?$""", re.I)
_TOOL = re.compile(r"\b(?:[\w-]+\s+)?MCP\s+(?:server|tool)\b|\bmcp__[\w-]+", re.I)
_CLI = re.compile(r"\b([a-zA-Z][a-zA-Z0-9.-]*) CLI\b|(?:\bcommand -v|(?:^|[`$])\s*(?:which|type -p))\s+`?([a-zA-Z][\w.-]*)\b")
_CLI_FILLER = {"a", "an", "the", "its", "with", "and", "all", "any", "use", "or", "subsequent",
               "native", "this", "that", "your", "using", "their", "via", "local", "installed",
               "complete", "concrete", "separate", "another", "older", "initial", "exclude"}
# Labels describe observable actions, not proficiency.
_ACTIONS = {
    "审查": r"\b(?:audit|auditing|review|reviewing)\b|审查|审计|复核",
    "实现": r"\b(?:implement|implementing|build|building|write|writing|develop)\b|实现|编写|开发",
    "迁移": r"\b(?:migrate|migration|port|porting)\b|移植|迁移",
    "调试": r"\b(?:debug|debugging|diagnose|troubleshoot)\b|调试|排障",
    "测试": r"\b(?:test|testing|tests)\b|测试",
    "部署": r"\b(?:deploy|deploying|deployment)\b|部署",
    "查询": r"\b(?:ask|query|lookup|search|questions|explain|explanation)\b|查询|问答|解释",
    "规划": r"\b(?:plan|planning|plans)\b|规划|计划",
    "计划执行": r"(?<!before )\bexecut\w*\b.{0,45}\bplans?\b|\bplans? (?:to execute|execution)\b|执行计划",
    "全仓范围": r"\b(?:whole|entire|full) (?:repo|repository|codebase|project)|repo-wide|全仓|整个项目",
    "变更范围": r"\b(?:diff|pull request|patch|change set|review of a change)\b|本次变更|改动范围",
}
_ACTIONS = {k: re.compile(v, re.I) for k, v in _ACTIONS.items()}


def _capabilities(row):
    body = body_of(row["guide"])
    summary = row.get("description") or body[:300]
    labels = [k for k, rule in _ACTIONS.items() if rule.search(summary)]
    titles = dict.fromkeys(p.title for p in split_guide(body) if p.title != "Introduction")
    return (labels + list(titles)[:5] or [" ".join(summary.split())[:80]])[:10]


def _read_wrapper(base, name):
    """Only inspect small text stubs inside the snapshot, never links or absolute paths."""
    parts = PurePosixPath(name).parts
    if not (base and parts) or ".." in parts or parts[0].startswith("/"):
        return ""
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        return ""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(base, flags | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        info = os.stat(parts[-1], dir_fd=fd, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 4096:
            return ""
        child = os.open(parts[-1], flags, dir_fd=fd)
        with os.fdopen(child, "rb") as stream:
            if not os.path.samestat(info, os.fstat(stream.fileno())):
                raise ValueError("file changed during scan")
            return stream.read(4096).decode("utf-8", errors="ignore")
    finally:
        os.close(fd)


def _paths(row, line, by_name):
    for target, asset in _SIBLING.findall(line):
        if target in (".", ".."):
            continue
        known = by_name.get(target.casefold(), ())
        if not known and asset != "SKILL.md":
            yield "external", f"../{target}/{asset}", None, ""
            continue
        available = any(x["readable"] and asset in x["assets"] for x in known)
        yield "skill", known[0]["name"] if known else target, available, f"../{target}/{asset}"
    assets = row["assets"]
    for raw in _FILE.findall(line) + _LINK.findall(line):
        path = raw.removeprefix("./").rstrip(".")
        if path.startswith("../") and not path.startswith("../../"):
            continue  # already recorded with its sibling
        if path.startswith(("$", "<", "~", "/")) or ".." in path.split("/"):
            yield "external", path, None, ""
        elif path != "SKILL.md":
            kind = "script" if path.startswith("scripts/") else "resource"
            if kind == "resource" and "." not in path.split("/")[-1] and path not in assets:
                continue
            if path not in assets and not re.search(
                r"\]\(|\b(?:run|read|invoke|open|execute|bash|node|python3?|sh)\b|执行|运行|读取", line, re.I
            ):
                continue
            yield kind, path, path in assets, ""


def _mentions(line, matcher):
    for m in matcher.finditer(line):
        left, right = line[max(0, m.start()-70):m.start()], line[m.end():m.end()+48]
        if right.startswith((".md", "/")) or left.endswith("."):
            continue
        if left.endswith("/") and not re.search(r"(?:^|[\s`])/$", left):
            continue
        if re.match(r"\s+v?\d", right):
            continue  # version constraint on a software package
        command = _COMMAND.search(left)
        # Bare "use <name>" can refer to software rather than a skill.
        if command and command[0].strip().lower() == "use" and "-" not in m[0]:
            command = None
        if (command or re.match(r"[`'\"* ]*(?:skill\b|技能)", right, re.I)
                or re.search(r"\b[\w-]+:$", left) or left.endswith("$")
                or left.strip() == "/" or re.search(r"(?:invoke|launch|auto-trigger)[ `]+/$", left, re.I)):
            yield m[0]


def _directives(text):
    """Ignore instructional examples but retain actual command blocks."""
    marker = ""
    example_level = 0
    for num, line in enumerate(text.splitlines(), 1):
        if fence := FENCE.match(line):
            if not marker:
                marker = fence[1]
            elif fence[1].startswith(marker):
                marker = ""
            continue
        if not marker and (heading := HEADING.match(line)):
            depth = len(line.lstrip().split()[0])
            if depth <= example_level:
                example_level = 0
            if not example_level and _EXAMPLE.search(heading[1]):
                example_level = depth
        if not line.strip() or example_level or _EXAMPLE.search(line) or _NEGATED.search(line):
            continue
        yield num, line


def host_requirements(guide):
    """Compare external references across versions without touching the host or executing anything."""
    return {target for _, line in _directives(guide)
            for kind, target, _, _ in _paths({"assets": ()}, line, {})
            if kind == "external" and not _OPTIONAL.search(line)}


def analyze(rows, *, instructions=()):
    """Build inbound edges after parsing all rows, including same-name alternatives."""
    by_name = defaultdict(list)
    by_folder = defaultdict(list)
    for row in rows:
        if row["name"]:
            by_name[row["name"].casefold()].append(row)
            by_folder[(row.get("directory") or row["name"]).casefold()].append(row)
    names = "|".join(map(re.escape, sorted(by_name, key=len, reverse=True)))
    match = re.compile(r"(?<![a-z0-9_-])(?:" + (names or r"(?!)") + r")(?![a-z0-9_-])", re.I)
    output = {}
    inbound = defaultdict(set)
    for row in rows:
        deps, warnings = {}, []

        def add(kind, target, available, origin, optional=False, path=""):
            if kind == "skill":
                candidates = by_name.get(target.casefold())
                if candidates:
                    target = candidates[0]["name"]
                if target.casefold() == row["name"].casefold():
                    return
                if not optional:
                    inbound[target.casefold()].add(row["name"])
            key = kind, target
            if key in deps:
                prev = deps[key]
                if optional != prev["optional"]:
                    if optional:
                        return
                elif available is not False or prev["available"] is False:
                    return
            state = {True: "已定位", False: "未找到或不可读", None: "宿主依赖待核实"}[available]
            evidence = f"{origin} 引用 {path or target}，{state}"
            deps[key] = dict(kind=kind, target=target, available=available,
                             evidence=evidence, optional=optional)
            if available is not True:
                warnings.append(evidence)

        if row["readable"]:
            for num, line in _directives(row["guide"]):
                optional = bool(_OPTIONAL.search(line))
                origin = f"SKILL.md 第 {num} 行"
                for kind, target, available, path in _paths(row, line, by_folder):
                    ancillary = (kind == "resource" and target.lower() in {"contributing.md", "license.md",
                                 "changelog.md", "code_of_conduct.md"} and
                                 not re.search(r"\b(?:required|must|prerequisite)\b|必须|必需", line, re.I))
                    add(kind, target, available, origin, optional or ancillary, path)
                for target in _mentions(line, match):
                    add("skill", target, any(x["readable"] for x in by_name[target.casefold()]), origin, optional)
                for target in _REQUIRED.findall(line):
                    if target.casefold() not in by_name:
                        add("skill", target, None, origin, optional)
                for tool in _TOOL.findall(line):
                    add("tool", tool, None, origin, optional)
                for cli, executable in _CLI.findall(line):
                    if cli.casefold() not in _CLI_FILLER:
                        add("tool", executable or f"{cli} CLI", None, origin, optional)
            # Standalone packages can include a working-looking wrapper whose
            # actual entry point lives in a plugin two directories above it.
            scripts = [x for x in row["assets"] if x.endswith((".mjs", ".cjs", ".js", ".sh", ".py"))]
            for script in sorted(scripts)[:32]:
                try:
                    text = _read_wrapper(row.get("base"), script)
                except (OSError, ValueError):
                    warnings.append(f"{script} 无法在技能目录内安全核实")
                    continue
                for target in _FORWARD.findall(text):
                    add("external", target, None, script)
            if len(scripts) > 32:
                warnings.append("脚本较多，仅核查前 32 个小型转发脚本")
        else:
            warnings.append("主指南不可读，无法判断能力与依赖")
        output[row["id"]] = dict(requires=list(deps.values()), warnings=list(dict.fromkeys(warnings)),
                                 capabilities=_capabilities(row) if row["readable"] else [])

    instructed = set()
    for text in instructions:
        for _, line in _directives(text):
            instructed.update(name.casefold() for name in _mentions(line, match))
            for m in match.finditer(line):
                if line[m.end():].startswith("/SKILL.md"):
                    instructed.add(m[0].casefold())
    for row in rows:
        result = output[row["id"]]
        key = row["name"].casefold()
        required = sorted(inbound[key])
        if key in instructed:
            result["warnings"].append("用户指令在 AGENTS.md 中明确提及此技能，需保留并核对入口")
        mutual = [name for name in required if row["name"] in inbound[name.casefold()]]
        if mutual:
            result["warnings"].append("双向引用 " + "、".join(mutual) + "，调整入口前需核查两边引用路径")
        result.update(required_by=required, protected=bool(required or key in instructed),
                      instructed=key in instructed)
    return output
