"""Strict registration parsing, provenance and verified single-source reads."""

from dataclasses import dataclass
from pathlib import Path
import hashlib
import os
import re
import stat
import tomllib

from . import variants

EGO_LAYOUT = re.compile(r"\d+(?:\.\d+){2,4}/Resources/ego-skills/ego-browser")
ERRORS = (OSError, RuntimeError, ValueError)


def failure_reason(exc):
    if isinstance(exc, (FileNotFoundError, NotADirectoryError)):
        return "missing"
    return {
        "implementation changed": "changed",
        "inactive implementation": "inactive",
        "manual invocation only": "disabled",
        "implementation disabled": "disabled",
    }.get(str(exc), "invalid")


def metadata(base):
    """Read only bounded scalar metadata, never parse arbitrary YAML objects."""
    doc = base / "SKILL.md"
    if doc.is_symlink() or not doc.is_file():
        raise ValueError("invalid source document")
    with doc.open("rb") as stream:
        data = stream.read(16384).splitlines()
    if not data or data[0] != b"---" or b"---" not in data[1:]:
        return {}
    result = {}
    nested = False
    for line in data[1 : data.index(b"---", 1)]:
        text = line.decode()
        if not text or text.lstrip().startswith("#"):
            continue
        key, _, value = text.strip().partition(":")
        if not text[0].isspace():
            nested = key == "metadata"
        elif not nested or key != "version":
            continue
        if key in ("name", "description", "version"):
            if key in result:
                raise ValueError("duplicate metadata field")
            result[key] = value.strip().strip("\"'")
    if not re.fullmatch(r"[a-zA-Z0-9_+.~-]{0,80}", result.get("version", "")):
        result.pop("version")
    return result


@dataclass(frozen=True)
class Source:
    name: str
    provider: str
    kind: str
    path: Path
    root: Path
    version: str = ""
    builtin: bool = False
    priority: int = 0
    registry_id: int | None = None
    variant: dict | None = None
    workspace_root: Path | None = None

    def verify(self):
        if self.variant and self.variant.get("source_disabled"):
            raise ValueError("implementation disabled")
        if self.variant and self.variant.get("snapshot"):
            from .version_store import object_path

            # A deliberate, approved snapshot can outlive its upstream. Never use
            # it to bypass an explicit manual-only policy or a replaced directory.
            if self.workspace_root is None or self.path.resolve() != self.path:
                raise ValueError("untrusted path")
            current = self.path / "SKILL.md"
            if current.is_symlink():
                raise ValueError("untrusted path")
            if current.exists():
                variants.checked_text(self.path)
                if metadata(self.path).get("name") != self.name:
                    raise ValueError("source identity mismatch")
            base = object_path(self.workspace_root, self.variant["fingerprint"])
        else:
            base = self.path.resolve(strict=True)
        if not (self.variant or {}).get("snapshot") and (
            self.root.resolve(strict=True) != self.root or not base.is_relative_to(self.root)
        ):
            raise ValueError("untrusted path")
        if self.builtin and not EGO_LAYOUT.fullmatch(base.relative_to(self.root).as_posix()):
            raise ValueError("unexpected ego layout")
        if self.variant:
            (base / "SKILL.md").lstat()  # report an absent document separately from an invalid one
        fields = metadata(base)
        if self.variant:
            if any((folder / ".orphaned_at").exists() for folder in (base, *base.parents[:4])):
                raise ValueError("inactive implementation")
            variants.checked_text(base, self.variant["fingerprint"])
        if fields.get("name") != self.name:
            raise ValueError("source identity mismatch")
        if (self.builtin or self.version) and not fields.get("version"):
            raise ValueError("missing source version")
        return base, fields


def absolute(value):
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError("invalid source path")
    path = Path(value).expanduser()
    if not path.is_absolute() or ".." in path.parts or path == path.parent:
        raise ValueError("expected absolute non-root source path")
    return path


REGISTRY_LIMIT = 1024 * 1024


def registered_source(row, index, workspace_root=None):
    from .policy import agent_id

    if (
        not isinstance(row, dict)
        or row.keys()
        - variants.VARIANT_KEYS
        - variants.VERSION_KEYS
        - {"name", "provider", "kind", "path", "root", "version", "agents", "preferred", "priority"}
        or not all(
            isinstance(row.get(k), str) and 0 < len(row[k].strip()) <= 120
            for k in ("name", "provider", "kind")
        )
        or type(row.get("preferred", False)) is not bool
        or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", row["name"])
        or row["kind"] not in ("project", "external")
        or not isinstance(row.get("version", ""), str)
    ):
        raise ValueError("invalid source registration")
    priority = row.get("priority", int(row.get("preferred", False)))
    if type(priority) is not int or not 0 <= priority <= 999:
        raise ValueError("invalid source priority")
    if "agents" in row:
        if not isinstance(row["agents"], list) or not all(isinstance(a, str) for a in row["agents"]):
            raise ValueError("expected agent list")
        for agent in row["agents"]:
            agent_id(agent)
    return Source(
        row["name"],
        row["provider"],
        row["kind"],
        absolute(row.get("path")),
        absolute(row.get("root")),
        row.get("version", ""),
        priority=priority,
        registry_id=index,
        variant=variants.registration(row),
        workspace_root=workspace_root,
    )


def parse_registry(raw):
    if len(raw) > REGISTRY_LIMIT:
        raise ValueError("source registry too large")
    data = tomllib.loads(raw.decode("utf-8"))
    if (
        data.keys() - {"sources", "ego_lite"}
        or type(data.get("ego_lite", True)) is not bool
        or not isinstance(data.get("sources", []), list)
    ):
        raise ValueError("invalid source registry")
    for index, row in enumerate(data.get("sources", [])):
        registered_source(row, index)
    return data


@dataclass(frozen=True)
class Registry:
    raw: bytes
    data: dict
    root: Path | None = None

    @property
    def revision(self):
        return hashlib.sha256(self.raw).hexdigest()

    @classmethod
    def read(cls, workspace):
        if workspace is None:
            return cls(b"", {})
        path = workspace.root / "sources.toml"
        if workspace.root.is_symlink() or path.is_symlink():
            raise ValueError("sources.toml cannot be a link")
        try:
            if not stat.S_ISREG(path.lstat().st_mode):
                raise ValueError("expected regular sources.toml")
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            with os.fdopen(os.open(path, flags), "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise ValueError("expected regular sources.toml")
                raw = stream.read(REGISTRY_LIMIT + 1)
        except FileNotFoundError:
            return cls(b"", {})
        return cls(raw, parse_registry(raw), workspace.root)
