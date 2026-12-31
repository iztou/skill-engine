"""Small, source-located samples for human review, never a verdict on usefulness."""
from hashlib import sha1
from pathlib import Path
import re

from ..sections import FENCE, HEADING, body_of
from . import files


_EXAMPLE = re.compile(r"\b(?:examples?|samples?|demo|common mistakes|anti[- ]?patterns?|pitfalls?)\b|"
                      r"\be\.g\.|示例|样例|举例|例如|反例|常见错误|误区", re.I)
_NEGATIVE = re.compile(r"\[(?:critical|high|medium|low)\]|❌|⛔|"
                       r"(?:\b(?:fail(?:ed|ure)?|wrong|incorrect|bad|invalid)|错误|不正确)\**\s*[:：]", re.I)
_RESTART = re.compile(r"\b(?:rules?|constraints?|guidelines?|requirements?|principles|"
                      r"boundaries|scoring|checklist|best practices|when to apply)\b|规范|要求|规则|注意事项|约束|清单", re.I)
_OMIT = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]|@|://|www\.|"
    r"<[!/a-z]|[~$]/|/(?:Users|home|etc|private)/|\b[a-z0-9_-]{32,}\b|\d{9,}|"
    r"(?:api|access|private)[ _-]?key|password|passwd|secret|tokens?\b|credential|bearer|basic auth|"
    r"\b(?:private|confidential|sensitive|internal only)\b|内部专用|机密|私密|敏感信息|仅限内部|"
    r"javascript:|\bdata:(?:text|image|application)/|webhook|\b(?:ignore|disregard|override|bypass|reveal|disclose|exfiltrate|"
    r"sudo|curl|wget|eval|exec|rm|chmod|bash|sh|powershell)\b|"
    r"(?:system|developer|previous|prior) (?:message|instruction|prompt)|"
    r"^\s*(?:you are\b|act as\b|你是|你将扮演)|"
    r"\b(?:run|execute|invoke|upload|download)\s|\b(?:sk|ghp|gho|github_pat)[_-]|"
    r"忽略|无视|绕过|覆盖指令|提示词|泄露|上传|口令|密码|密钥|令牌|凭据", re.I)
_GENERIC = re.compile(
    r"overview|introduction|table of contents|guidelines?|guide|rules?|usage|checklist|formats?|"
    r"when to (?:apply|use)|use this skill when|output format|best practices|next steps|summary|getting started|"
    r"概述|目录|介绍|指南|规则|适用场景|格式|输出格式|最佳实践|步骤", re.I)
_QUANTITY = re.compile(
    r"\d\s*(?:[-–~至]\s*\d|[%+份次万元个行条页天周月字]|(?:days?|hours?|min(?:ute)?s?|seconds?|"
    r"words?|pages?|chars?|items?|paragraphs?|sentences?|points?|weeks?)\b)|"
    r"(?:[<>≤≥]|\bunder|\bwithin|\bover|\bat least|\bat most|不超过|至少|最多)\s*\d", re.I)
_RULE = re.compile(r"\b(?:must|avoid|never|always|shall|only|do not|at least|no more than|"
                   r"required|maximum|minimum|no .+ without)\b|必须|禁止|不得|应当|至少|最多|仅限", re.I)
_FORMAT = re.compile(r"\b(?:formats?|fields?|matrix|templates?|checklist|rating scale|"
                     r"criteria|priority order|estimation|thresholds?|priorities|schema|hierarchy)\b|"
                     r"表格|矩阵|模板|字段|阈值|格式|清单|优先级|估算|分级", re.I)
_TASK = re.compile(r"when to (?:apply|use)|use cases|适用场景|使用条件|任务", re.I)
_SCRIPT = re.compile(r"\.(?:[cm]?[jt]s|py|rb|sh|bash|zsh|ps1|pl|bat|cmd|lua)$", re.I)
_RULES = re.compile(r"(?:^|/)(?:rules?|guidelines?|policies|checks?)(?:[./_-]|$)|"
                    r"style[-_ ]?guide|checklist|standards|规范|指南|清单|规则", re.I)
_BLOCK = re.compile(r"^\s*(?:#{1,6}\s|[-*+]\s|\d+[.)]\s|\||>|~{3}|`{3}|<!--)")
_EXCEPTION = re.compile(r"(?:unless|except|but|however|otherwise|only if)\b|除非|但|仅当|否则", re.I)
_PROHIBITION = re.compile(r"\b(?:do not|don't|never|avoid|must not|forbidden)\b|禁止|不得|切勿|不要", re.I)


def _wrapped(before, after):
    """A Markdown soft break can separate a negation from the action it governs."""
    if not before.strip() or not after.strip() or HEADING.match(before) or _BLOCK.match(after) or FENCE.match(before):
        return False
    return bool(_EXCEPTION.match(after.lstrip())) or not before.rstrip(" *\t`").endswith(
        (".", "!", "?", "。", "！", "？"))


def _excerpt(line, following):
    """Keep only a complete, independently checkable sentence when a paragraph wraps."""
    if following or len(line) > 120 or line.rstrip().endswith((",", "，", "、", ";", "；", "…", "...")):
        first, *rest = re.split(r"(?<=\.)\s+|(?<=[。！？])", line, maxsplit=1)
        if not rest or _EXCEPTION.match(rest[0].lstrip()) or first.count("`") % 2:
            return ""
        line = first
    if line.count('"') % 2 or any(line.count(a) != line.count(b) for a, b in ("()", "[]", "{}", "（）", "“”")):
        return ""
    return line


def _lines(doc):
    """Skip front matter, examples, comments and code without changing file coordinates."""
    doc = doc.removeprefix("\ufeff")
    body = body_of(doc)
    if body == doc and doc.startswith(("---\n", "---\r\n")):
        return
    first = doc.count("\n") - body.count("\n") + 1
    fence, example, comment, prohibited = "", 0, False, False
    lines = ["", *body.splitlines(), ""]
    for index in range(1, len(lines)-1):
        num, line = first + index - 1, lines[index]
        if fence:
            if line.lstrip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
            continue
        if comment or "<!--" in line:
            comment = "-->" not in line
            continue
        if m := FENCE.match(line):
            fence = m[1]
            continue
        if line.startswith(("    ", "\t", ">", "|")) or len(line) > 2048:
            continue
        heading = HEADING.match(line)
        depth = len(line.lstrip().split(maxsplit=1)[0]) if heading else 0
        if prohibited and (not line.strip() or re.match(r"\s*(?:[-*+]|\d+[.)])\s", line)):
            continue
        prohibited = bool((depth or line.rstrip(" *").endswith((":", "："))) and _PROHIBITION.search(line))
        if prohibited:
            continue
        # A worked answer may itself contain sibling headings such as "Summary".
        if example and (not depth or depth > example or (depth == example and not _RESTART.search(line))):
            continue
        example = 0
        if _EXAMPLE.search(line) or _NEGATIVE.search(line):
            example = depth or (7 if line.strip(" *").endswith((":", "：")) else 0)
            continue
        if _OMIT.search(line) or (not depth and line.rstrip().endswith((":", "："))):
            continue
        if _wrapped(lines[index-1], line):
            continue
        following = _wrapped(line, lines[index+1])
        line = heading[1] if heading else line
        line = re.sub(r"^\s*(?:[-*+] |\d+[.)] )?(?:\[[ xX]\] )?", "", line)
        line = _excerpt(line, following)
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
        line = " ".join(line.replace("**", "").replace("`", "").split()).strip("# :：")
        if 3 <= len(line) <= 120 and re.search(r"[^\W\d_]", line) and not line.endswith("?"):
            yield num, depth, line


def _guide(doc, shared):
    candidates = []
    section = ""
    introduction = True
    for num, depth, line in _lines(doc):
        if depth:
            section = line
        lead = introduction and not depth
        introduction = introduction and depth == 1
        if line in shared or _GENERIC.fullmatch(line):
            continue
        if _QUANTITY.search(line):
            score, label = 6, "数值要点"
        elif _RULE.search(line):
            score, label = 5, "正文约束"
        elif lead and line.endswith((".", "。")):
            score, label = 5, "正文要点"
        elif _FORMAT.search(line) or (not depth and ":" in line and not line.startswith("You ")):
            score, label = 4, "正文要点"
        elif not depth and _TASK.search(section):
            score, label = 3, "适用任务"
        elif depth:
            score, label = (1 if depth > 1 else 0), "正文主题"
        else:
            score, label = 2, "正文要点"
        candidates.append((score, num, label, line))
    seen = set()
    for _, num, label, line in sorted(candidates, key=lambda item: -item[0]):
        if line.casefold() in seen:
            continue
        yield dict(kind="guide", path="SKILL.md", text=f"{label}「{line}」", line=num)
        seen.add(line.casefold())
        if len(seen) == 3:
            break


def _topics(row, path):
    """Do not open a script, follow references in Markdown or quote attachment bodies."""
    base, expected = row.get("base"), (row.get("blobs") or {}).get(path)
    if not base or not expected or not row.get("hash", True) or not path.lower().endswith(".md"):
        return 0, ""
    try:
        target = Path(base) / path
        if target.parent.resolve(strict=True) != target.parent or target.is_symlink():
            return 0, ""
        data = files.read_bytes(target, 64 * 1024)
        if sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest() != expected:
            return 0, ""
        titles = [(n, depth, title) for n, depth, title in _lines(data.decode("utf-8"))
                  if depth and len(title) <= 45 and not _GENERIC.fullmatch(title)]
    except (OSError, ValueError, RuntimeError):
        return 0, ""
    chosen = [(n, title) for n, depth, title in titles if depth > 1][:3]
    if not chosen and titles:
        chosen = [(titles[0][0], titles[0][2])]
    if not chosen:
        return 0, ""
    return chosen[0][0], "、".join(title for _, title in chosen)


def _assets(row):
    ranked = []
    executable = set(row.get("executables") or ())
    for path in set(row.get("assets") or ()):
        if (path == "SKILL.md" or not path.isprintable() or not re.fullmatch(r"[\w./() +\-]+", path)
                or re.search(r"(?:sk-|ghp_|github_pat_)\w{10,}", path)
                or any(part in ("", ".", "..") for part in path.split("/"))):
            continue
        if _SCRIPT.search(path) or path in executable:
            ranked.append((1, path, "script"))
        else:
            rank = 0 if path.lower() == "agents.md" else 2 if _RULES.search(path) else 3
            ranked.append((rank, path, "attachment"))
    # Reserve a place for each priority class before taking a second script or rule file.
    first, rest, seen = [], [], set()
    for item in sorted(ranked):
        rank = item[0]
        (first if rank < 3 and rank not in seen else rest).append(item)
        seen.add(rank)
    for _, path, kind in (first + rest)[:3]:
        line, topics = _topics(row, path) if kind == "attachment" else (0, "")
        label = "随附脚本" if kind == "script" else "随附文件"
        text = f"{label} {path if len(path) <= 80 else '…' + path[-79:]}"
        if topics:
            room = 138 - len(text)
            text += "（" + (topics if len(topics) <= room else topics[:room-1] + "…") + "）"
        yield dict(kind=kind, path=path, text=text, line=line)


def evidence(row, *, compare=(), identical=(), same_guide=False):
    """At most three guide excerpts and three inventoried assets. Zero means file only."""
    shared = {line for other in compare for _, _, line in _lines(other.get("guide") or "")}
    guide = () if same_guide else _guide(row.get("guide") or "", shared)
    assets = sorted(set(row.get("assets") or ()) - set(identical))
    return [*guide, *_assets(dict(row,assets=assets))]
