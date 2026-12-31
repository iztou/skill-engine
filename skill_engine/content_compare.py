"""Read-only evidence for same-name conflicts that provenance alone cannot settle."""
from dataclasses import dataclass
import os
from pathlib import Path
import re

SCRIPT = re.compile(r"(?<![\w-])scripts/[\w.-]+\.(?:py|sh|js|mjs|ts|ps1)\b")
HEADING = re.compile(r"^#{1,4} +(.+)$")
RESOURCES = ("scripts", "references", "reference")
CATALOG = "This catalogue entry advertises the skill in OpenDesign"
# Open Design's gallery and its main directory can present a template differently.
GALLERY_FIELDS = set("""
name description od tags triggers en_name zh_name en_description zh_description category
scenario aspect_hint emoji featured recommended example_desc example_format example_id
example_name example_source_label example_source_url example_tagline
""".split())


# These labels describe differences only. Mentions are never a score or proof of usability.
SIGNALS = {
    "editor_sdk": "editor_sdk", "tencent_docs_local": "本地文档 MCP", "sheet-agent": "sheet-agent",
    "openpyxl": "openpyxl", "docx-js": "docx-js", "pptxgenjs": "PptxGenJS",
    "smartsheet": "智能表格", "qwoffice": "QWOffice", "libreoffice": "LibreOffice",
    "grok bot": "Grok Bot", "hermes agent": "Hermes Agent", "handoff.md": "HANDOFF.md",
    "openai/sky": "Sky", "@oai/sky": "Sky", "playwright": "Playwright", "mcp": "MCP",
    "deepseek": "DeepSeek", "claude": "Claude", "codex": "Codex", "qoder": "Qoder",
    "workbuddy": "WorkBuddy", "opendesign": "OpenDesign", "qwenwork": "Qwen Work",
    "data-od-repeat": "列表数据绑定", "nextstep": "错误后续指引", "inline-end": "双向排版",
    "runtime navigation": "演示导航", "export exclusively to png": "仅导出 PNG",
    "kebab-case artifact slug": "按作品命名", "askuserquestion": "交互式澄清",
}


def differences(guides):
    signals = []
    for guide in guides:
        text = (guide.profile["summary"] + " " + guide.body).casefold()
        signals.append({label for word, label in SIGNALS.items() if word in text})
    common = set.intersection(*signals)
    for guide, labels in zip(guides, signals):
        guide.profile["mentions"] = sorted(labels - common)[:5]


def inventory(path, budget):
    """Count files in conventional directories only. Never open auxiliary files."""
    counts = [0, 0]
    files = set()
    for index, folder in enumerate(RESOURCES):
        base = path / folder
        if base.is_symlink():
            return None, None, set()
        if not base.exists():
            continue
        pending = [base]
        while pending:
            directory = pending.pop()
            with os.scandir(directory) as entries:
                for entry in entries:
                    budget[0] -= 1
                    child = Path(entry.path)
                    relative = child.relative_to(path)
                    if (budget[0] < 0 or len(relative.parts) > 8 or entry.is_symlink()
                            or len(files) >= 512 or entry.name == "node_modules"):
                        return None, None, set()
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(child)
                    elif entry.is_file(follow_symlinks=False):
                        if entry.name == ".DS_Store" or "__pycache__" in relative.parts:
                            continue
                        files.add(str(relative))
                        counts[min(index, 1)] += 1
                    else:
                        return None, None, set()
    return counts[0], counts[1], files


def outline(body):
    titles = []
    fence = ""
    for line in body.splitlines():
        marker = line.lstrip()[:3]
        if marker in ("~~~", "```"):
            if marker == fence:
                fence = ""
            elif not fence:
                fence = marker
            continue
        match = HEADING.match(line)
        if match and not fence and not line.startswith("# "):
            titles.append(match[1].strip()[:72])
            if len(titles) == 4:
                break
    return titles


def description(header):
    lines = header.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("description:"):
            text = line.partition(":")[2].strip()
            if text in ("|", ">", "|-", ">-", "|+", ">+", ""):
                parts = []
                for extra in lines[i+1:]:
                    if extra and not extra[0].isspace():
                        break
                    parts.append(extra.strip())
                text = " ".join(parts)
            return " ".join(text.strip("'\"").split())[:180]
    return ""


@dataclass
class Guide:
    item: dict
    header: str
    body: str
    profile: dict
    calls: set
    missing: set
    stub: bool

    @property
    def path(self):
        return Path(self.item["path"])

    @property
    def usable(self):
        return (not self.stub and self.profile["scripts"] is not None and not self.missing
                and len(self.profile["headings"]) >= 2)

    def note(self, text):
        self.profile["detail"] = text


def inspect(item, clusters, read, budget):
    path = Path(item["path"])
    data = read(path / "SKILL.md").replace("\r\n", "\n")
    header, sep, body = data.partition("\n---\n")
    if not sep or not body.strip():
        raise ValueError("missing guide")
    body = body.strip("\n")
    scripts, refs, files = inventory(path, budget)
    calls = set(SCRIPT.findall(body))
    missing = calls - files
    stub = (item["kind"] == "app" and path.parent.name == "skills"
            and path.parent.parent.name == "open-design" and CATALOG in body
            and "install the upstream" in " ".join(body.split())
            and "## What it does" in body and "## Source" in body
            and "## How to use" in body and not scripts and not refs)
    detail = "包含工作说明"
    if scripts is None:
        detail = "配套目录无法完整核验"
    elif stub:
        detail = "仅提供发现和安装指引，原工作流未随附"
    elif missing:
        detail = "本目录未找到 " + "、".join(sorted(missing)[:2])[:105]
    elif calls:
        detail = f"正文引用的 {len(calls)} 个 scripts/ 文件均存在"
    elif "example.html" in body and "examples" in path.parts:
        detail = "以示例页面为基础的工作流"
    elif "MCP" in body:
        detail = "涉及 MCP 工具，需核实当前环境可用性"
    profile = dict(summary=description(header), headings=outline(body), chars=len(body),
                   scripts=scripts, references=refs, detail=detail,
                   cluster=clusters.setdefault(body, len(clusters)+1))
    return Guide(item, header, body, profile, calls, missing, stub)


def catalog_match(stub, workflow):
    """The sole implementation must address the advertised topic, not just share a name."""
    topic = stub.body.partition("## What it does")[2].split("##", 1)[0]
    def words(text):
        return set(re.findall("[a-z0-9]{3,}", text.casefold()))
    common = (words(topic) & words(workflow.body)) - set(
        "and the for with from are using use skill this that into only useful not your can".split())
    if len(common) < 3 or not workflow.usable:
        return False
    if stub.calls and (not stub.calls <= workflow.calls or workflow.missing):
        return False
    workflow.note("提供具体操作步骤，与目录简介共有主题词 " + "、".join(sorted(common, key=lambda w: (-len(w), w))[:4]))
    return True


def comparable_header(main, sample):
    def operational(header):
        keep = []
        include = False
        for line in header.splitlines():
            if line and not line[0].isspace():
                include = line.partition(":")[0] not in GALLERY_FIELDS
            if include:
                # A quoted description and the same plain scalar describe the same field.
                parts = line.partition("description: ")
                keep.append(parts[0] + parts[1] + parts[2].strip('"') if parts[1] else line)
        return keep
    return operational(main.header) == operational(sample.header)


def template_choice(main, sample):
    if any(g.profile["scripts"] is None for g in (main, sample)) or main.missing:
        return None
    a, b = main.body, sample.body
    if not comparable_header(main, sample):
        return None
    if a == b:
        return "body", "正文相同", "同一应用的工作正文一致，展示信息或触发描述有差异，优先正式目录，保留示例附件"
    lines_a, lines_b = set(a.splitlines()), set(b.splitlines())
    if (main.calls and main.calls == sample.calls and sample.missing
            and a.splitlines()[0] == b.splitlines()[0]
            and len(lines_a & lines_b) >= 0.8 * max(len(lines_a), len(lines_b))):
        return "scripts", "引用脚本齐全", "两份指南引用相同脚本，只有正式目录提供全部入口，未执行脚本"
    # Restrict soft-wrap matching to ordinary paragraphs. Preserve code, tables and list structure.
    def paragraphs(text):
        lines, fence = [], ""
        for line in text.splitlines():
            marker = line.lstrip()[:3]
            if marker in ("~~~", "```"):
                if marker == fence:
                    fence = ""
                elif not fence:
                    fence = marker
            if (not fence and lines and lines[-1] and not lines[-1].endswith(("  ", "\\"))
                    and re.match(r"^[A-Za-z]", line) and re.match(r"^[A-Za-z]", lines[-1])):
                lines[-1] += " " + line
            else:
                lines.append(line)
        return lines
    if paragraphs(a) == paragraphs(b):
        return "wrap", "正文换行差异", "同一应用的普通段落合并软换行后相同，优先正式目录"
    if a.splitlines()[0] != b.splitlines()[0]:
        return None
    guard = "**Identity guard.**"
    if guard in a and guard not in b:
        before, _, after = a.partition(guard)
        paragraph, _, rest = after.partition("\n\n")
        if ("Do not infer the current user's display name" in " ".join(paragraph.split())
                and "neutral wording" in paragraph and "example.html" in paragraph
                and len(paragraph) < 420 and "mock content only" in paragraph
                and b.startswith(before.rstrip()) and rest):
            # Only allow the accompanying greeting/owner substitutions, not changed actions.
            def neutral(text):
                return [line for line in text.splitlines() if line.strip() and not re.search(
                    r"^\s*(?:Left: `☀ |Right of (?:name|greeting):|digest subject \(e.g.|"
                    r"then page title `|\x60🗂 Type:|\*\"(?:[\w-]+, )?你昨天)", line)]
            if neutral(before + rest) == neutral(b):
                return "identity", "示例身份保护", "正式版明确禁止将示例姓名当作当前用户，保留原有简报流程"
    marker = "## Host integration contract (REQUIRED)"
    if marker in a and marker not in b:
        before, _, after = a.partition(marker)
        if ("OpenDesign viewer toolbar" in after and "postMessage" in after
                and b.startswith(before) and after.endswith(b[len(before):]) and b[len(before):].startswith("## ")):
            return "host", "宿主交互说明", "正式版保留原流程，并补充 OpenDesign 工具栏与页面间的通信要求"
    return None


def host_choice(guides, agent, host, manifest):
    if not host:
        return None
    native = []
    for guide in guides:
        p = guide.path
        if not guide.usable or p.parent.name != "skills" or p.name.casefold() != guide.item["name"].casefold():
            continue
        base = p.parents[1]
        if (agent == "codex" and base.parent == Path.home()/".codex/plugins/cache/openai-primary-runtime"/p.name
                and not (base / ".orphaned_at").exists()):
            info = manifest(base/".codex-plugin/plugin.json")
            if (info.get("name") == p.name and info.get("version") == base.name
                    and isinstance(info.get("author"), dict) and info["author"].get("name") == "OpenAI"
                    and re.search(r"\bCodex\b", str(info.get("description", "")))
                    and ":codex-file-citation" in guide.body):
                native.append(guide)
        if (base.name == host and guide.item["kind"] == "plugin" and len(guides) == 2
                and not (base.parent/".orphaned_at").exists()
                and any(g.path == base.parent/"skills"/p.name for g in guides)
                and f"{host}/skills/{p.name}/" in guide.body):
            guide.note("正文引用目标 Agent 部署路径，登记后仍需核实该路径")
            return guide, "adapter", "同插件专用适配", f"同一插件同时提供通用版和 {agent} 专版，目录及正文路径均匹配目标 Agent"
    if len(native) == 1:
        native[0].note("Codex 运行时清单与正文中的文件引用协议匹配")
        return native[0], "runtime", "目标运行时适配", "唯一匹配 Codex 主运行时插件清单与文件引用协议的版本，仅推荐给 Codex"
    return None


def compare(group, options, pair, agent, host, read, manifest, budget):
    clusters = {}
    guides = [inspect(i, clusters, read, budget) for i in group]
    for option, guide in zip(options, guides):
        option["profile"] = guide.profile
    differences(guides)
    manual = [g for g in guides if re.search(
        r"""(?im)^disable-model-invocation:[ \t]*['"]?(?:true|yes|on)\b""", g.header)]
    if manual:
        for guide in manual:
            guide.note("声明 disable-model-invocation，需手动触发")
        return None, "content_review", dict(category="调用限制", summary="存在明确限制模型自动调用的来源，需先核对触发方式和宿主要求")
    choice = host_choice(guides, agent, host, manifest)
    stubs = [g for g in guides if g.stub]
    workflows = [g for g in guides if not g.stub]
    if not choice and stubs and len(workflows) == 1:
        candidate = workflows[0]
        if (all(g.profile["scripts"] is not None and catalog_match(g, candidate) for g in stubs)
                and not any((parent/".orphaned_at").exists() for parent in candidate.path.parents[:4])):
            choice = candidate, "workflow", "工作流与目录指引", "一方仅指引安装，另一方提供同主题的实际步骤，优先工作流，外部依赖仍需核实"
    if not choice and pair and not stubs:
        main, sample = [next(g for g in guides if g.item is item) for item in pair]
        match = template_choice(main, sample)
        if match:
            choice = main, *match
    if choice:
        winner, rule, title, reason = choice
        return winner.item, "content_" + rule, dict(category=title, summary=reason)

    if len(clusters) == 1:
        title, reason = "正文相同，配套待核对", "正文一致，但插件、触发条件或配套文件未证实等价，不能直接替换"
    elif pair:
        title, reason = "工作步骤有差异", "正式版与示例版有不同的操作要求，需根据运行环境和预期输出选择"
    elif len({g.path.name for g in guides}) > 1 and len({g.path.parent for g in guides}) == 1:
        title, reason = "适用对象不同", "同一应用提供了面向不同对象的入口，请按目标选择 " + " / ".join(g.path.name[:45] for g in guides[:4])
    elif any(g.profile["scripts"] is None for g in guides):
        title, reason = "配套文件未核实", "发现链接、特殊文件或扫描超限，无法完整核实脚本及参考目录"
    elif stubs and len(workflows) <= 1:
        title, reason = "工作流证据不足", "存在目录指引，但无法确认另一份指南是否完整覆盖所述任务"
    elif stubs:
        title, reason = "存在多份工作流", "可排除仅提供安装说明的目录，但仍需核实其他版本的功能和依赖"
    elif len(clusters) < len(guides):
        title, reason = "部分正文重复", f"{len(guides)} 个来源包含 {len(clusters)} 种正文，正文相同的来源仍可能搭配不同脚本"
    else:
        title, reason = "功能或环境待确认", "存在不同的操作流程，无法根据正文长度或文件数量判断优劣，请对照简介、章节和依赖"
    return None, "content_review", dict(category=title, summary=reason)
