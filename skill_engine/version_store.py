"""Private, content-addressed guide snapshots. No commands, assets or companion files."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import stat
import time

from .recommendations import small_file
from .variants import checked_text

KEEP = 5
HEX = re.compile(r"[0-9a-f]{64}")
FLAGS = {"snapshot", "rejected_sha256", "source_disabled", "generation"}


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=True, sort_keys=True).encode()).hexdigest()


def lineage(row):
    # Path, displayed version and content change independently of the reviewed identity.
    return digest([row["agents"], row["name"], row["provider"], row["label"]])


def original(row):
    return {k: v for k, v in row.items() if k not in FLAGS}


def folder(root, *parts, create=False):
    path = root
    if path.is_symlink() or path.resolve() != path:
        raise ValueError("invalid archive root")
    for name in ("versions", *parts):
        path = path / name
        if create:
            path.mkdir(mode=0o700, exist_ok=True)
        if not stat.S_ISDIR(path.lstat().st_mode):
            raise ValueError("archive path must be a directory")
    return path


def object_path(root, fingerprint, create=False):
    if not HEX.fullmatch(fingerprint):
        raise ValueError("invalid archived version")
    return folder(root, "objects", fingerprint, create=create)


def read_object(root, fingerprint):
    return checked_text(object_path(root, fingerprint), fingerprint)


@dataclass(frozen=True)
class Pending:
    key: str
    fingerprint: str
    guide: bytes
    manifest: bytes
    expired: set


@dataclass
class Store:
    root: Path

    def versions(self, row):
        from .source_registry import registered_source

        key = lineage(row)
        try:
            raw = small_file(folder(self.root, "history") / (key + ".json"))
        except FileNotFoundError:
            return []
        records = json.loads(raw)
        if not isinstance(records, list) or len(records) > KEEP:
            raise ValueError("invalid history")
        for entry in records:
            if (
                not isinstance(entry, dict)
                or set(entry) != {"ts", "id", "registration"}
                or type(entry["ts"]) not in (int, float)
            ):
                raise ValueError("invalid version")
            reg = entry["registration"]
            src = registered_source(reg, 0)
            if not src.variant or lineage(reg) != key or digest(reg) != entry["id"] or original(reg) != reg:
                raise ValueError("invalid archived registration")
        return records

    def prepare(self, row, guide):
        """Build an in-memory proposal. A failed batch must not retain its guide bodies."""
        reg = original(row)
        sha = reg["guide_sha256"]
        raw = guide.encode()
        if hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError("implementation changed")
        records = self.versions(reg)
        revision = digest(reg)
        if records and records[0]["id"] == revision:
            return None
        new = [dict(ts=time.time(), id=revision, registration=reg)]
        new.extend(r for r in records if r["id"] != revision)
        data = json.dumps(new[:KEEP], ensure_ascii=False, separators=(",", ":")).encode()
        if len(data) > 96 * 1024:
            raise ValueError("history too large")
        return Pending(lineage(reg), sha, raw, data, {r["registration"]["guide_sha256"] for r in new[KEEP:]})

    def save(self, pending, commit=None):
        """Publish the registry last. A failed confirmation must not leave selectable history."""
        from .source_editor import atomic_write

        pending = [p for p in pending if p is not None]
        expired = set()
        saved, created = [], []
        try:
            for proposal in pending:
                file = object_path(self.root, proposal.fingerprint, create=True) / "SKILL.md"
                if not file.exists():
                    atomic_write(file, proposal.guide)
                    created.append(file)
                if read_object(self.root, proposal.fingerprint).encode() != proposal.guide:
                    raise ValueError("invalid snapshot")
                path = folder(self.root, "history", create=True) / (proposal.key + ".json")
                previous = small_file(path).encode("utf-8") if path.exists() else None
                atomic_write(path, proposal.manifest)
                saved.append((path, previous))
                expired.update(proposal.expired)
            if commit is not None:
                commit()
        except Exception:
            for path, previous in reversed(saved):
                if previous is None:
                    path.unlink(missing_ok=True)
                else:
                    atomic_write(path, previous)
            for file in created:
                file.unlink(missing_ok=True)
                try:
                    file.parent.rmdir()
                except OSError:
                    pass
            raise
        if expired:
            self.collect(expired)

    def collect(self, expired):
        """Delete only our own known, intact, expired objects. Shared objects stay alive."""
        from .source_registry import Registry

        try:
            for path in folder(self.root, "history").glob("*.json"):
                for entry in json.loads(small_file(path)):
                    expired.discard(entry["registration"]["guide_sha256"])
            for row in Registry.read(self).data.get("sources", []):
                expired.discard(row.get("guide_sha256"))
            for sha in expired:
                path = object_path(self.root, sha)
                read_object(self.root, sha)
                (path / "SKILL.md").unlink()
                path.rmdir()
        except (KeyError, ValueError, TypeError, OSError, RuntimeError):
            # An unrelated corrupt manifest must never invalidate a successful approval.
            return
