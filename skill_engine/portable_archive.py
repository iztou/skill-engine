"""Versioned workspace transfer. Only state, never arbitrary folders or generated executables."""

from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from tempfile import TemporaryDirectory
import time
import zipfile
import zlib

from .lifecycle import _path
from .manager import MAX_BYTES
from .source_registry import Registry, REGISTRY_LIMIT
from .version_store import Store, lineage, read_object
from .workspace import Workspace, WorkspaceView

DATABASES = {
    "console.sqlite": {
        "agents": {"agent", "enabled", "bundle", "revision"},
        "rules": {"agent", "name", "mode"},
    },
    "events.sqlite": {
        "events": {
            "id",
            "ts",
            "agent",
            "source",
            "decision",
            "reason",
            "skill",
            "score",
            "elapsed_ms",
            "query_chars",
            "bytes",
            "retrieval",
        }
    },
}
REGISTRIES = ("sources.toml", "sources.toml.bak")
HISTORY = re.compile(r"versions/history/([a-f0-9]{64})[.]json")
OBJECT = re.compile(r"versions/objects/([a-f0-9]{64})/SKILL[.]md")
MANIFEST = "manifest.json"
FORMAT = "skill-engine-workspace"
LIMIT = 512 * 1024 * 1024
MAX_ITEMS = 8192


def _allowance(name):
    if name in DATABASES:
        return LIMIT
    if name in REGISTRIES:
        return REGISTRY_LIMIT
    if name == MANIFEST:
        return 2 * 1024 * 1024
    if HISTORY.fullmatch(name) or OBJECT.fullmatch(name):
        return MAX_BYTES
    raise ValueError("invalid workspace archive member")


def _regular(path, limit):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
        raise ValueError("expected a bounded, regular, non-link file")
    return info.st_size


def _children(directory):
    if directory.is_symlink():
        raise ValueError("linked snapshot directory")
    return directory.iterdir() if directory.exists() else ()


def _files(root):
    yield from DATABASES
    for name in REGISTRIES:
        file = root / name
        if file.exists() or file.is_symlink():
            yield name
    versions = root / "versions"
    if versions.is_symlink():
        raise ValueError("linked versions directory")
    for file in _children(versions / "history"):
        if file.name != ".DS_Store":
            yield file.relative_to(root).as_posix()
    for folder in _children(versions / "objects"):
        if folder.name == ".DS_Store":
            continue
        if not stat.S_ISDIR(folder.lstat().st_mode):
            raise ValueError("linked or invalid snapshot folder")
        yield (folder / "SKILL.md").relative_to(root).as_posix()


def _database(root, name, mode="ro"):
    path = root / name
    _regular(path, LIMIT)
    if path.lstat().st_nlink != 1:
        raise ValueError("shared database file")
    for ext in ("-wal", "-shm", "-journal"):
        if (root / (name + ext)).is_symlink():
            raise ValueError("linked database sidecar")
    db = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, timeout=5)
    db.execute("PRAGMA trusted_schema=OFF")
    return db


def validate_workspace(root):
    """Validate state without following any paths referenced by an imported registration."""
    files = []
    total = 0
    for name in _files(root):
        total += _regular(root / name, _allowance(name))
        files.append(name)
        if total > LIMIT or len(files) >= MAX_ITEMS:
            raise ValueError("workspace exceeds archive limits")
    for name, required in DATABASES.items():
        with closing(_database(root, name)) as db:
            objects = db.execute("SELECT type,name,sql FROM sqlite_schema").fetchall()
            if (
                not required.keys() <= {n for typ, n, _ in objects if typ == "table"}
                or any(
                    typ in ("trigger", "view") or (sql or "").upper().startswith("CREATE VIRTUAL")
                    for typ, _, sql in objects
                )
                or db.execute("PRAGMA quick_check").fetchone() != ("ok",)
                or db.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise ValueError("incompatible or damaged workspace database")
            for table, columns in required.items():
                if not columns <= {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
                    raise ValueError("incompatible workspace columns")
    registry = Registry.read(WorkspaceView(root))
    objects = set()
    for name in files:
        match = OBJECT.fullmatch(name)
        if match:
            read_object(root, match[1])
            objects.add(match[1])
    for row in registry.data.get("sources", []):
        if row.get("snapshot") and row["guide_sha256"] not in objects:
            raise ValueError("missing active snapshot")
    for name in files:
        match = HISTORY.fullmatch(name)
        if match:
            records = json.loads((root / name).read_bytes())
            if (
                not isinstance(records, list)
                or not records
                or lineage(records[0]["registration"]) != match[1]
            ):
                raise ValueError("invalid history manifest")
            for item in Store(root).versions(records[0]["registration"]):
                if item["registration"]["guide_sha256"] not in objects:
                    raise ValueError("missing snapshot")
    return files


def _snapshot(source, target):
    deadline = time.monotonic() + 30

    def check_time(status, remaining, total):
        if time.monotonic() > deadline:
            raise TimeoutError("workspace is busy, try again")

    with closing(_database(source.parent, source.name)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst, progress=check_time)
    target.chmod(0o600)


def _copy(stream, sink, expected):
    h = sha256()
    size = 0
    while block := stream.read(1024 * 1024):
        size += len(block)
        if size > expected:
            raise ValueError("workspace file larger than expected")
        sink.write(block)
        h.update(block)
    if size != expected:
        raise ValueError("workspace file changed during copy")
    return h.hexdigest()


def backup(workspace, out):
    root, target = _path(workspace), _path(out)
    if target.exists() or target.is_relative_to(root):
        raise ValueError("backup requires a new file outside the workspace")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent, prefix=".engine-backup-") as tmp:
        staging = Path(tmp)
        # Hold the same write reservation used by console registry changes until
        # both SQLite snapshots and all approved state have been captured.
        with closing(_database(root, "console.sqlite", "rw")) as guard:
            guard.execute("BEGIN IMMEDIATE")
            files = validate_workspace(root)
            for name in DATABASES:
                _snapshot(root / name, staging / name)
            for name in files:
                if name in DATABASES:
                    continue
                dest = staging / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
                with os.fdopen(os.open(root / name, flags), "rb") as stream, dest.open("xb") as sink:
                    _copy(stream, sink, _regular(root / name, _allowance(name)))
        validate_workspace(staging)
        bundle = staging / "state.zip"
        hashes = {}
        with zipfile.ZipFile(bundle, "x", zipfile.ZIP_DEFLATED) as archive:
            for name in files:
                member = staging / name
                with member.open("rb") as src, archive.open(name, "w") as sink:
                    hashes[name] = _copy(src, sink, member.stat().st_size)
            archive.writestr(MANIFEST, json.dumps(dict(format=FORMAT, schema=1, files=hashes)))
        bundle.chmod(0o600)
        os.link(bundle, target)
    return dict(schema=1, archive=str(target), files=len(files), workspace=str(root))


def _unpack(archive, root):
    members = archive.infolist()
    if not 1 <= len(members) <= MAX_ITEMS:
        raise ValueError("unexpected archive size")
    names = set()
    total = 0
    for member in members:
        name = member.filename
        total += member.file_size
        if (
            name != member.orig_filename
            or name in names
            or member.file_size > _allowance(name)
            or total > LIMIT + _allowance(MANIFEST)
            or stat.S_IFMT(member.external_attr >> 16) not in (0, stat.S_IFREG)
            or member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
            or member.flag_bits & 1
        ):
            raise ValueError("invalid portable archive member")
        names.add(name)
    if MANIFEST not in names or not set(DATABASES) <= names:
        raise ValueError("incomplete workspace archive")
    meta = json.loads(archive.read(MANIFEST))
    if (
        not isinstance(meta, dict)
        or meta.get("format") != FORMAT
        or meta.get("schema") != 1
        or not isinstance(meta.get("files"), dict)
        or set(meta["files"]) != names - {MANIFEST}
    ):
        raise ValueError("incorrect workspace manifest")
    for name, expected in meta["files"].items():
        path = root / name
        # mkdir(parents=True) applies its mode only to the last component.
        folder = root
        for part in Path(name).parts[:-1]:
            folder = folder / part
            folder.mkdir(mode=0o700, exist_ok=True)
        with archive.open(name) as src, path.open("xb") as sink:
            actual = _copy(src, sink, archive.getinfo(name).file_size)
        if actual != expected:
            raise ValueError("workspace archive checksum mismatch")
        path.chmod(0o600)


def restore(archive, workspace):
    target, source = _path(workspace), _path(archive)
    if target.exists():
        raise FileExistsError("restore requires a new workspace directory")
    _regular(source, LIMIT + 16 * 1024 * 1024)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent, prefix=".engine-restore-") as tmp:
        staged = Path(tmp) / "workspace"
        staged.mkdir(mode=0o700)
        try:
            with zipfile.ZipFile(source, "r") as bundle:
                _unpack(bundle, staged)
        except (zipfile.BadZipFile, zlib.error, EOFError) as exc:
            raise ValueError("invalid workspace archive") from exc
        files = validate_workspace(staged)
        work = Workspace(staged)
        # Bundle executables contain installation-specific paths. Require rebuilding
        # them explicitly after migration instead of executing stale launchers.
        with closing(work.db()) as db, db:
            count = db.execute("UPDATE agents SET bundle='' WHERE bundle!=''").rowcount
        if target.is_symlink() or target.exists():
            raise FileExistsError("workspace created concurrently")
        staged.rename(target)
    return dict(schema=1, workspace=str(target), files=len(files), adapters_to_restage=count)


def migrate(workspace, out):
    root, target = _path(workspace), _path(out)
    if target.exists() or target.is_relative_to(root):
        raise ValueError("migration requires a new directory outside the original workspace")
    with TemporaryDirectory() as tmp:
        path = Path(tmp).resolve() / "state.zip"
        backup(root, path)
        result = restore(path, target)
    return dict(result, original=str(root))
