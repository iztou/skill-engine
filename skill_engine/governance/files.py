"""Bounded inputs used by the analyst. Never execute an installed skill."""
from contextlib import closing, contextmanager
import os
from pathlib import Path
import re
import sqlite3
import stat
from tempfile import TemporaryDirectory


def read_bytes(path, limit):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
        raise ValueError("not a bounded regular file")
    with os.fdopen(os.open(path, flags), "rb") as stream:
        current = os.fstat(stream.fileno())
        if not stat.S_ISREG(current.st_mode) or not os.path.samestat(info, current):
            raise ValueError("file changed during scan")
        data = stream.read(limit + 1)
        if len(data) != info.st_size or os.fstat(stream.fileno()).st_mtime_ns != info.st_mtime_ns:
            raise ValueError("file changed during scan")
        return data


def text(path, limit=256 * 1024):
    return read_bytes(path, limit).decode("utf-8")


def github(value):
    """Only display a public-form GitHub repo; never retain credentials or query strings."""
    if not isinstance(value, str):
        return ""
    match = re.fullmatch(r"(?:(?:https?://|ssh://git@)github\.com/|git@github\.com:)?"
                         r"([\w.-]{1,100}/[\w.-]{1,100})(?:/(?:tree|blob)/[^?#]+|/)?",
                         value.strip(), re.ASCII | re.I)
    if match:
        slug = match[1].removesuffix(".git")
        if all(s and s not in {".", ".."} and not s.startswith("-") for s in slug.split("/")):
            return slug
    return ""


def _stamp(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("expected ordinary SQLite file")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


@contextmanager
def database(path: Path):
    """Read a private stable image. SQLite mode=ro alone can still create or update -shm."""
    wal = path.with_name(path.name + "-wal")
    journal = path.with_name(path.name + "-journal")
    with TemporaryDirectory(prefix="skill-library-") as tmp:
        clone = Path(tmp) / "view.db"
        for _ in range(3):
            before = _stamp(path), _stamp(wal)
            if _stamp(journal) and journal.stat().st_size:
                raise ValueError("数据库正在写入或需要恢复，请稍后重试")
            try:
                data = read_bytes(path, 128 * 1024 * 1024)
                log = read_bytes(wal, 128 * 1024 * 1024) if before[1] else b""
            except (FileNotFoundError, ValueError):
                if before != (_stamp(path), _stamp(wal)):
                    continue
                raise
            if before == (_stamp(path), _stamp(wal)) and not (_stamp(journal) and journal.stat().st_size):
                break
        else:
            raise ValueError("数据库持续变化，请重新扫描")
        clone.write_bytes(data)
        if log:
            clone.with_name("view.db-wal").write_bytes(log)
        with closing(sqlite3.connect(clone.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            yield db
