"""Common read-only catalog for Skills Manager and explicit standalone installations."""
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
import sqlite3

from .core import Skill
from . import composition_routing

MAX_BYTES = 96 * 1024


@dataclass(frozen=True)
class Target:
    tool: str
    path: Path
    mode: str
    status: str


class Manager:
    def __init__(self, directory: Path):
        directory = directory.expanduser().resolve(strict=True)
        self.paths = {}
        self.targets = defaultdict(list)
        self.disabled = set()
        self.invalid = 0
        self.composition = None
        self._pilot_ids = set()
        self._home = directory
        marker = directory / "skill-engine.json"
        if marker.exists() or marker.is_symlink():
            self.backend = "directory"
            self._directory(directory)
        else:
            self.backend = "manager"
            self._manager(directory)

    def _manager(self, directory):
        self.library = (directory / "skills").resolve(strict=True)
        tags = defaultdict(list)
        db_path = (directory / "skills-manager.db").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(db_path, uri=True, timeout=2)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            for uid, tag in db.execute("SELECT skill_id,tag FROM skill_tags ORDER BY tag"):
                tags[uid].append(tag)
            skills = []
            for uid, name, desc, path, enabled, status in db.execute(
                "SELECT id,name,description,central_path,enabled,status FROM skills ORDER BY name,id"
            ):
                if not uid or not name or uid in self.paths:
                    raise ValueError("invalid skill identity")
                self.paths[uid] = Path(path)
                if enabled != 1 or status != "ok":
                    self.disabled.add(uid)
                skills.append(Skill(uid, name, desc or "", tuple(tags[uid])))
            for uid, tool, path, mode, status in db.execute(
                "SELECT skill_id,tool,target_path,mode,status FROM skill_targets"
            ):
                self.targets[uid].append(Target(tool, Path(path), mode, status))
        self.skills = composition_routing.project(self, directory, skills)

    def _directory(self, directory):
        # A database error must never silently switch the caller to another backend.
        from .portable_home import settings, check_library, local_entry
        config = settings(directory)
        self.library = check_library(directory / config["library"])
        self._stamps = {}
        skills = []
        for base in sorted(self.library.iterdir()):
            if base.name.startswith(".") or not base.is_dir():
                continue
            try:
                skill, enabled, stamp = local_entry(base)
            except (OSError, RuntimeError, ValueError):
                self.invalid += 1
                continue
            self.paths[skill.id] = base
            self._stamps[skill.id] = stamp
            if not enabled:
                self.disabled.add(skill.id)
            skills.append(skill)
        self.skills = tuple(skills)

    def base(self, uid):
        if self.composition and uid in self.composition.hidden_ids:
            raise PermissionError("composition member is private")
        path = self.paths[uid]
        if (not path.is_absolute() or path.parent.resolve() != self.library
                or path.name.startswith(".") or path.is_symlink() or not path.is_dir()):
            raise ValueError("invalid central skill directory")
        return path.resolve(strict=True)

    def read(self, uid, file, lines):
        if uid in self.disabled:
            raise PermissionError("inactive library entry")
        composition_routing.verify(self, uid)
        base = self.base(uid)
        fingerprint = self._stamps[uid] if self.backend == "directory" else ""
        document = read_markdown(base, file, lines, fingerprint=fingerprint)
        composition_routing.verify(self, uid)
        if self.backend == "directory":
            from .portable_home import local_entry
            _, enabled, stamp = local_entry(base)
            if not enabled or stamp != self._stamps[uid]:
                raise PermissionError("local guide changed, route again")
        return document


def read_markdown(base, file, lines, *, fingerprint=""):
    rel = Path(file)
    if rel.is_absolute() or rel.suffix.lower() != ".md" or any(
        part.startswith(".") for part in rel.parts
    ):
        raise ValueError("only relative Markdown paths are allowed")
    path = (base / rel).resolve(strict=True)
    if (not path.is_relative_to(base) or not path.is_file() or path.suffix.lower() != ".md"
            or any(part.startswith(".") for part in path.relative_to(base).parts)):
        raise ValueError("invalid or escaping Markdown path")
    first, last = 1, None
    if lines is not None:
        if not re.fullmatch(r"[1-9][0-9]*:[1-9][0-9]*", lines):
            raise ValueError("expected --lines START:END")
        first, last = map(int, lines.split(":"))
        if last < first:
            raise ValueError("invalid line range")
    data = bytearray()
    if fingerprint and path.samefile(base / "SKILL.md"):
        from .variants import checked_text
        # Slice only this immutable, verified copy, never a second open of the live file.
        try:
            stream = BytesIO(checked_text(base, fingerprint).encode())
        except ValueError as exc:
            raise PermissionError("guide changed, route again") from exc
    else:
        stream = path.open("rb")
    with stream as f:
        i = 0
        while last is None or i < last:
            line = f.readline(MAX_BYTES + 1)
            if not line:
                break
            i += 1
            if len(line) > MAX_BYTES or (i >= first and len(data) + len(line) > MAX_BYTES):
                raise ValueError("96 KiB read limit exceeded, use shorter lines or --lines")
            if i >= first:
                data.extend(line)
        more = bool(f.read(1))
    if not data:
        raise ValueError("empty document or range")
    return dict(source=str(path), bytes=len(data), content=data.decode("utf-8"), more=more)
