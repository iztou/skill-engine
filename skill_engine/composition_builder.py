"""Pure compiler for the two Markdown-only Ponytail review scopes."""
from difflib import unified_diff
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from .composition import MEMBERS, NAME
from .governance.files import read_bytes
from .manager import MAX_BYTES

VERSION = 1
_REFERENCES = dict(zip(MEMBERS, ("references/audit.md", "references/review.md")))
_DIFF_LIMIT = 32 * 1024
_HEADER = re.compile(r"\A---\r?\n(.*?)^---(?:\r?\n|\Z)", re.M | re.S)

# The destination is a reference file one level below the new entry. An
# upstream path, invocation requirement or sibling skill needs human review.
_DEPENDENCY = re.compile(
    r"(?<![\w-])(?:scripts?|references?|assets|templates|rules|skills)/\S+"
    r"|(?:\.\.?/|~/|\$\{?\w*SKILL[_\w]*\}?/)\S+"
    r"|(?<![\w:/])/[\w.-]+/\S+|\b(?:bash|sh|node|python[23]?)\s+[\w./-]+\.(?:py|[cm]?js|sh)\b"
    r"|\]\(\s*(?!https?://|#)[^\s)]+"
    r"|\b(?:mcp__\w+|mcp (?:server|tool)|required (?:sub-)?skill)\b"
    r"|\b(?:load|invoke|use|requires?)\s+(?:the\s+)?(?:(?:skill\s+|\$)[\w-]+|[\w-]+\s+skill\b)"
    r"|(?:必需|依赖|加载|调用)技能", re.I)

_GUIDE = """---
name: ponytail-quality
description: "Read-only code quality review for a whole repository, package, PR, diff or commit. 全仓审查、目录审计、变更审查、冗余和过度设计检查。"
---

# Ponytail quality review

只读审查，只提交报告。Read the selected guide relative to this skill directory.
Follow its checks and report format. Do not change any code or files.

- **repository · 全仓或指定目录审查** — For a codebase audit, package review or
  repository-wide search for bloat, read [the audit guide](references/audit.md).
  Use the named scope, defaulting to the whole repository.
- **changes · 本次变更审查** — For a PR, diff, branch, staged changes or a commit,
  read [the change review guide](references/review.md). Honor the requested range.
  With no range, review uncommitted changes, then the last commit if there are none.

范围不清时先澄清。If the intended scope is unclear, ask before reading either guide.
Use both only when both scopes are explicitly requested, and report them separately.
"""


def digest(files: dict[str, bytes]) -> str:
    """Match governance.inventory.package for a tree of non-executable files."""
    assets = {name: (sha256(raw).hexdigest(), False) for name, raw in files.items()}
    return sha256(json.dumps(assets, sort_keys=True).encode()).hexdigest()


def _directory(base, expected):
    if base.parent.is_symlink() or base.is_symlink() or not base.is_dir():
        raise ValueError(f"{base.name} 必须是独立目录，不能使用链接。")
    missing = set(expected)
    with os.scandir(base) as entries:
        for entry in entries:
            if entry.name not in missing:
                raise ValueError(f"{base.name} 含未支持的配套文件或目录，需要复核。")
            missing.remove(entry.name)
    if missing:
        raise ValueError(f"{base.name} 缺少 {', '.join(sorted(missing))}。")


def _read(path):
    info = path.lstat()
    if info.st_mode & 0o111 or info.st_nlink != 1:
        raise ValueError(f"{path.name} 不允许可执行文件或链接。")
    try:
        raw = read_bytes(path, MAX_BYTES)
        text = raw.decode("utf-8")
    except ValueError as exc:
        raise ValueError(f"{path.name} 必须是 96 KiB 内可安全读取的 UTF-8 文件。") from exc
    if not text.strip() or b"\0" in raw:
        raise ValueError(f"{path.name} 必须是非空的 UTF-8 文本。")
    return raw


def _body(raw, name):
    """Parse only the two fields this recipe can safely discard."""
    text = raw.decode()
    match = _HEADER.match(text)
    if not match or match.end() > 16384 or not text[match.end():].strip():
        raise ValueError(f"{name} 的 SKILL.md 缺少完整元数据或正文。")
    fields = {}
    block = False
    for line in match[1].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if block and line.startswith(" "):
            continue
        key, sep, value = line.partition(":")
        if not sep or key not in ("name", "description") or key in fields:
            raise ValueError(f"{name} 元数据重复或含未支持的调用条件，需要复核。")
        fields[key] = value.strip()
        block = key == "description" and fields[key] in (">", ">-", ">+", "|", "|-", "|+")
    if fields.get("name") not in (name, f"'{name}'", f'"{name}"'):
        raise ValueError(f"{name} 的声明名称与来源不符。")
    return text[match.end():].encode()


def build(sources: dict[str, Path]) -> dict[str, bytes]:
    """Compile in memory only. Do not normalize whitespace or rewrite either body."""
    if set(sources) != set(MEMBERS):
        raise ValueError("本次试点必须同时提供 ponytail-audit 和 ponytail-review。")
    files = {}
    for name, destination in _REFERENCES.items():
        base = sources[name]
        try:
            _directory(base, {"SKILL.md"})
            body = _body(_read(base / "SKILL.md"), name)
        except OSError as exc:
            raise ValueError(f"无法安全读取 {name} 的原件。") from exc
        if _DEPENDENCY.search(body.decode()):
            raise ValueError(f"{name} 正文引用了外部文件、工具或技能，需要复核。")
        files[destination] = body
    # Pin section/selection caches even when only a reference changed.
    marker = f"\n<!-- references-sha256: {digest(files)} -->\n"
    files["SKILL.md"] = (_GUIDE + marker).encode()
    return files


def read_package(base: Path) -> dict[str, bytes]:
    """Read exactly the deployable tree, including both reference bodies."""
    try:
        _directory(base, {"SKILL.md", "references"})
        _directory(base / "references", {Path(rel).name for rel in _REFERENCES.values()})
        files = {rel: _read(base / rel) for rel in ("SKILL.md", *_REFERENCES.values())}
    except OSError as exc:
        raise ValueError("组合包缺失或无法安全读取。") from exc
    _body(files["SKILL.md"], NAME)
    return files


def diff(old: dict[str, bytes], new: dict[str, bytes]) -> str:
    """Bound the entire UTF-8 preview, including unusually long individual lines."""
    out = bytearray()
    # On sync, put the human-readable rule change before the entry's derived digest.
    for path in sorted(old.keys() | new.keys(), key=lambda p: (bool(old) and p == "SKILL.md", p)):
        if old.get(path) == new.get(path):
            continue
        before = old.get(path, b"").decode().splitlines(keepends=True)
        after = new.get(path, b"").decode().splitlines(keepends=True)
        for line in unified_diff(before, after,
                                 f"a/{path}" if path in old else "/dev/null",
                                 f"b/{path}" if path in new else "/dev/null"):
            out.extend(line.encode())
            if not line.endswith("\n"):
                out.extend(b"\n\\ No newline at end of file\n")
            if len(out) > _DIFF_LIMIT:
                marker = "\n… 差异预览已截断。\n"
                return out[:_DIFF_LIMIT - len(marker.encode())].decode("utf-8", "ignore") + marker
    return out.decode()
