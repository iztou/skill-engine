"""The workspace switch is portable. Grants and reader leases never leave the local store."""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets
import sqlite3
import time

TTL = 15 * 60
KEEP = 512
FOLLOWUP_BYTES = 12_000
TOKEN = re.compile(r"c2-[a-f0-9]{48}")
DENIED = "selection unavailable; route the task again"


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def scope(service, allow):
    def path(p):
        return str(Path(p).resolve()) if p is not None else None
    return digest([service.agent, path(service.home), path(service.workspace.root), path(service.project),
                   path(service.policy), service.source, sorted(set(allow)), getattr(service, "session_scope", None)])


def token():
    return "c2-" + secrets.token_hex(24)


def _console(workspace):
    path = workspace.root / "console.sqlite"
    if (workspace.root.is_symlink() or path.is_symlink()
            or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1))
            or any(path.with_name(path.name + suffix).is_symlink()
                   for suffix in ("-wal", "-shm", "-journal"))):
        raise PermissionError(DENIED)
    return path


def _saved_enabled(workspace):
    """Read old or restored workspaces without adding any tables on ordinary offers."""
    path = _console(workspace)
    if not path.exists():
        return True
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='choice_policy'").fetchone():
            return True
        return db.execute("SELECT enabled FROM choice_policy WHERE id=1").fetchone() == (1,)


@contextmanager
def database(workspace, *, create=False):
    root = workspace.root
    path = root / "choices.sqlite"
    if root.is_symlink() or path.is_symlink():
        raise PermissionError(DENIED)
    if create:
        path.touch(mode=0o600, exist_ok=True)
    if not path.is_file() or (not create and not path.stat().st_size):
        raise PermissionError(DENIED)
    db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=3)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        with db:
            db.execute("BEGIN IMMEDIATE")
            if create:
                db.execute("CREATE TABLE IF NOT EXISTS setting (id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL)")
                db.execute("""CREATE TABLE IF NOT EXISTS requests(
                    id INTEGER PRIMARY KEY, scope TEXT, created REAL, remaining INTEGER, event_id INTEGER)""")
                db.execute("""CREATE TABLE IF NOT EXISTS grants(
                    ref TEXT PRIMARY KEY, request_id INTEGER REFERENCES requests(id) ON DELETE CASCADE,
                    task TEXT, data TEXT)""")
                db.execute("CREATE INDEX IF NOT EXISTS tasks ON grants(request_id, task)")
                db.execute("""CREATE TABLE IF NOT EXISTS readers(
                    id TEXT PRIMARY KEY, scope TEXT NOT NULL, created REAL NOT NULL)""")
                if not db.execute("SELECT 1 FROM setting WHERE id=1").fetchone():
                    db.execute("INSERT INTO setting VALUES (1,?)", (_saved_enabled(workspace),))
                    # A denied first probe must not roll back the empty schema with its request.
                    db.commit()
                    db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


def set_enabled(workspace, enabled):
    if type(enabled) is not bool:
        raise ValueError("expected a boolean")
    with database(workspace, create=True) as db:
        # Reserve the portable database only on explicit switch changes. Revoke the
        # transient grants in the same transaction as the archived policy update.
        path = _console(workspace)
        if not path.exists():  # An administrator may pause before first agent registration.
            path.touch(mode=0o600, exist_ok=False)
        db.execute("ATTACH DATABASE ? AS policy", (path.as_uri() + "?mode=rw",))
        db.execute("""CREATE TABLE IF NOT EXISTS policy.choice_policy (
            id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))""")
        db.execute("INSERT OR REPLACE INTO policy.choice_policy VALUES (1,?)", (enabled,))
        db.execute("UPDATE setting SET enabled=? WHERE id=1", (enabled,))
        if not enabled:
            db.execute("DELETE FROM requests")
            db.execute("DELETE FROM readers")


def enabled(workspace):
    if workspace is None:
        return True
    path = workspace.root / "choices.sqlite"
    if not path.exists() or not path.lstat().st_size:
        return _saved_enabled(workspace)
    with database(workspace) as db:
        return active(db)


def active(db):
    return db.execute("SELECT enabled FROM setting WHERE id=1").fetchone() == (1,)


def save(service, allow, items, event):
    if not items:
        return
    with database(service.workspace, create=True) as db:
        if not active(db):
            raise PermissionError(DENIED)
        now = time.time()
        db.execute("DELETE FROM requests WHERE created<? OR created>?", (now - TTL, now))
        db.execute("DELETE FROM requests WHERE id IN (SELECT id FROM requests ORDER BY id DESC LIMIT -1 OFFSET ?)",
                   (KEEP - 1,))
        request = db.execute("INSERT INTO requests(scope,created,remaining,event_id) VALUES (?,?,?,?)",
                             (scope(service, allow), now, FOLLOWUP_BYTES, event)).lastrowid
        db.executemany("INSERT INTO grants VALUES(?,?,?,?)", [
            (digest(ref), request, item["task"], json.dumps(dict(item, lease=getattr(service, "lease", None))))
            for ref, item in items
        ])


@contextmanager
def locked(service, reference, allow):
    """Serialize authorization, choice, page de-duplication and debit across processes."""
    if service.workspace is None or not isinstance(reference, str) or not TOKEN.fullmatch(reference):
        raise PermissionError(DENIED)
    key = digest(reference)
    with database(service.workspace) as db:
        row = db.execute("""SELECT r.id,r.scope,r.created,r.remaining,r.event_id,g.data
            FROM requests r JOIN grants g ON g.request_id=r.id WHERE g.ref=?""", (key,)).fetchone()
        if not row or not active(db) or row[1] != scope(service, allow) or not 0 <= time.time()-row[2] < TTL:
            raise PermissionError(DENIED)
        item = json.loads(row[5])
        if item.get("lease") and not verified(db, item["lease"], row[1]):
            raise PermissionError(DENIED)
        if item["status"] in ("declined", "blocked"):
            raise PermissionError(DENIED)
        was_open = item["status"] == "offered"
        if row[4]:
            path = service.workspace.root / "events.sqlite"
            if not path.is_file() or path.is_symlink():
                raise PermissionError(DENIED)
            db.execute("ATTACH DATABASE ? AS history", (path.as_uri() + "?mode=rw",))
        state = dict(remaining=row[3], event=row[4], db=db)
        yield item, state
        if not 0 <= state["remaining"] <= row[3]:
            raise ValueError("invalid shared byte debit")
        if was_open and item["status"] in ("declined", "selected"):
            # Every reference belongs to one immutable candidate set. Never re-open a sibling.
            db.execute("DELETE FROM grants WHERE request_id=? AND task=? AND ref!=?",
                       (row[0], item["task"], key))
        db.execute("UPDATE grants SET data=? WHERE ref=?", (json.dumps(item), key))
        db.execute("UPDATE requests SET remaining=? WHERE id=?", (state["remaining"], row[0]))


def verified(db, key, identity):
    row = db.execute("SELECT created FROM readers WHERE id=? AND scope=?", (key, identity)).fetchone()
    return bool(row and 0 <= time.time()-row[0] < TTL)


def probe(service, allow, reference=None):
    """An isolated reader round trip. Never inspect a real skill during a capability check."""
    if service.workspace is None or service.project is None:
        raise PermissionError(DENIED)
    identity = scope(service, allow)
    with database(service.workspace, create=True) as db:
        if not active(db):
            raise PermissionError(DENIED)
        now = time.time()
        db.execute("DELETE FROM readers WHERE created<? OR created>?", (now - TTL, now))
        db.execute("DELETE FROM readers WHERE id IN (SELECT id FROM readers ORDER BY created DESC LIMIT -1 OFFSET ?)",
                   (KEEP - 1,))
        if reference is not None:
            if not verified(db, digest(reference), identity):
                raise PermissionError(DENIED)
            db.execute("DELETE FROM readers WHERE id=?", (digest(reference),))
        value = ("q2-" if reference else "p2-") + secrets.token_hex(24)
        db.execute("INSERT INTO readers VALUES(?,?,?)", (digest(value), identity, now))
        if reference is None:
            return dict(schema=2, status="probe", reference=value, part="start")
        return dict(schema=2, status="ready", proof=value, expires_in=TTL)
