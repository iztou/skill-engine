"""Opt-in, shallow local directory adapter. No execution or implicit enrollment."""

from hashlib import sha256
import json
from pathlib import Path
import re

from .core import Skill

MARKER = "skill-engine.json"
APP = "skill-engine.pyz"


def no_manager(home):
    roots = {home, *(path.parent for path in (home, *home.parents) if path.name == "skills")}
    for root in roots:
        db = root / "skills-manager.db"
        if db.exists() or db.is_symlink():
            raise ValueError("standalone home must be separate from Skills Manager")


def settings(home):
    from .recommendations import small_file

    no_manager(home)
    marker = home / MARKER
    if not marker.is_file() or marker.is_symlink():
        raise ValueError("invalid standalone marker")
    data = json.loads(small_file(marker))
    if (
        not isinstance(data, dict)
        or set(data) - {"type", "schema", "library", "workspace", "launcher"}
        or data.get("type") != "directory"
        or type(data.get("schema")) is not int
        or data["schema"] != 1
    ):
        raise ValueError("invalid standalone configuration")
    for key, default in (("library", "skills"), ("workspace", "workspace")):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip() or "\0" in value:
            raise ValueError("invalid standalone directory")
        path = Path(value)
        if value != default and (not path.is_absolute() or ".." in path.parts or path == path.parent):
            raise ValueError("expected an absolute standalone directory")
    return data


def check_library(path):
    if not path.is_dir() or path.resolve(strict=True) != path or path == path.parent:
        raise ValueError("standalone library must be a real, non-root directory")
    no_manager(path)
    return path


def local_entry(base):
    """Use the same bounded metadata and invocation rules as external sources."""
    from .source_registry import metadata
    from .variants import checked_text

    if base.is_symlink() or not (base / "SKILL.md").is_file():
        raise ValueError("expected a regular skill folder")
    fields = metadata(base)
    name = fields.get("name", base.name)
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,119}", name):
        raise ValueError("invalid skill name")
    # Use distinct IDs even when two folders declare the same name. SourceCatalog
    # handles the resulting conflict using the same policy as managed entries.
    skill = Skill("local:" + base.name, name, fields.get("description", ""))
    try:
        guide = checked_text(base)
    except ValueError as exc:
        if str(exc) == "manual invocation only":
            return skill, False, ""
        raise
    if not guide.strip():
        raise ValueError("empty guide")
    return skill, True, sha256(guide.encode()).hexdigest()
