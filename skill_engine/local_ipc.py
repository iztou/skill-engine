"""Small standard-library transport shared by the Hook and the local model server."""
import hashlib
import json
import os
import re
from pathlib import Path
import socket
import stat
import time

MAX_FRAME = 65536
INITIAL_BYTES = 6000  # Complete desktop context, including its wrapper and the table of contents.
VERSION = 1


def turn_key(payload):
    """An unlinkable per-turn join key. Never pass a session ID or transcript path to storage."""
    pair = payload.get("session_id"), payload.get("turn_id")
    if all(isinstance(s, str) and 0 < len(s) <= 256 and "\x00" not in s for s in pair):
        return hashlib.sha256(("turn-v1\0" + "\0".join(pair)).encode()).hexdigest()[:32]


def endpoint(root):
    # Distinct checkouts must never share a policy or journal accidentally.
    key = hashlib.sha256(os.fsencode(Path(root).resolve())).hexdigest()[:16]
    home = Path.home()
    # macOS limits sun_path to 104 bytes including the terminator. Keep the
    # existing path for ordinary installations and the same ownership checks
    # for isolated clients whose real home is a long temporary directory.
    for folder in (home / "Library/Application Support/SkillEngine", home / ".skill-engine-ipc"):
        address = folder / (key + ".sock")
        if len(os.fsencode(address)) < 104:
            return address
    namespace = hashlib.sha256(os.fsencode(home)).hexdigest()[:16]
    return Path("/tmp") / f"skill-engine-{os.getuid()}-{namespace}" / (key + ".sock")


def check_directory(directory, create=False):
    if create:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("expected an owner-only Skill Engine socket directory")


def binding(root, session):
    # Derive an opaque file name only; never accept a path from the event.
    key = hashlib.sha256(("desktop-v2\0" + session).encode()).hexdigest()
    return Path(root) / ".cache" / "desktop-sessions" / ("binding-" + key)


def session_root(root, session):
    if not isinstance(session, str) or not 0 < len(session) <= 256:
        return root
    path = binding(root, session)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return root
    check_directory(path.parent)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
            or info.st_size != 32 or path.resolve() != path):
        raise PermissionError("invalid session binding")
    name = path.read_text("ascii")
    if not re.fullmatch("[a-f0-9]{32}", name):
        raise PermissionError("invalid session binding")
    slot = path.parent / name
    check_directory(slot)
    return slot


def encode(value):
    data = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    if len(data) > MAX_FRAME:
        raise ValueError("oversized Skill Engine message")
    return data + b"\n"


def receive(conn, timeout):
    end = time.monotonic() + timeout
    data = bytearray()
    while len(data) <= MAX_FRAME:
        remaining = end - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Skill Engine timeout")
        conn.settimeout(remaining)
        block = conn.recv(min(16384, MAX_FRAME + 1 - len(data)))
        if not block:
            break
        data.extend(block)
        if data.endswith(b"\n"):
            return json.loads(data)
    raise ValueError("invalid Skill Engine frame")


class Offline(Exception):
    """No request bytes were submitted. A cold fallback is safe."""


def request(address, prompt=None, timeout=2.0, *, cwd=None, delivery=None):
    message = {"v": VERSION, "op": "status" if prompt is None else "route"}
    if prompt is not None:
        message["prompt"] = prompt
        if delivery is not None:
            message["delivery"] = delivery
        if cwd is not None:
            message["cwd"] = cwd
    return exchange(address, message, timeout)


def exchange(address, message, timeout=2.0):
    frame = encode(message)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        try:
            check_directory(address.parent)
            info = address.lstat()
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise PermissionError("unsafe Skill Engine socket")
            conn.settimeout(min(timeout, 0.15))
            conn.connect(str(address))
        except OSError as exc:
            raise Offline() from exc
        # Once sent, do not retry a timed-out request or double-count the route.
        conn.settimeout(timeout)
        conn.sendall(frame)
        result = receive(conn, timeout)
    if not isinstance(result, dict) or result.get("v") != VERSION or result.get("ok") is not True:
        raise ValueError("Skill Engine could not process request")
    return result["data"]


def health(root):
    try:
        data = request(endpoint(root), timeout=0.25)
    except (Offline, OSError, ValueError, KeyError):
        return None
    return with_failures(data, root)


def _metrics_path(root):
    # Keep these counters outside the guide and route databases. Only an
    # existing, private directory owned by this user is a valid destination.
    directory = Path(root).resolve() / ".console"
    check_directory(directory)
    path = directory / "runtime-metrics.sqlite"
    if path.is_symlink() or path.exists() and not path.is_file():
        raise PermissionError("invalid runtime statistics")
    return path


def report_failure(root, agent, reason):
    """Best-effort client counters. No tasks, path names or exception strings."""
    from contextlib import closing
    import re
    import sqlite3
    if reason not in ("error", "timeout", "offline") or not re.fullmatch("[a-z][a-z0-9_.-]{0,47}", agent):
        return
    try:
        hour = int(time.time() // 3600)
        with closing(sqlite3.connect(_metrics_path(root), timeout=.08)) as db, db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("""CREATE TABLE IF NOT EXISTS failures (
                        hour INTEGER,agent TEXT,reason TEXT,num INTEGER,
                        PRIMARY KEY(hour,agent,reason))""")
            db.execute("DELETE FROM failures WHERE hour<=?", (hour-24,))
            db.execute("""INSERT INTO failures VALUES (?,?,?,1)
                       ON CONFLICT(hour,agent,reason) DO UPDATE SET num=num+1""", (hour,agent,reason))
    except (OSError, sqlite3.Error):
        pass


def with_failures(data, root):
    from contextlib import closing
    import sqlite3
    rows = []
    try:
        path = _metrics_path(root)
        if path.is_file():
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=.08)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                rows = db.execute("""SELECT agent,reason,SUM(num) FROM failures
                                  WHERE hour>? GROUP BY agent,reason""",
                                  (int(time.time() // 3600)-24,)).fetchall()
    except (OSError,sqlite3.Error):
        pass
    data.update(fail_open=0, timeouts=0, fallbacks=0, failure_hours=24)
    agents = data.setdefault("agents", {})
    for agent, reason, count in rows:
        info = agents.setdefault(agent, dict(requests=0, contexts=0, errors=0, p50_ms=0, p95_ms=0))
        for key, valid in (("fail_open", reason != "offline"), ("timeouts", reason == "timeout"),
                           ("fallbacks", reason == "offline")):
            info[key] = info.get(key, 0) + (count if valid else 0)
            data[key] += count if valid else 0
    return data
