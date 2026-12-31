"""Isolated console state. Only explicitly opted-in processes consult this store."""
from contextlib import closing
from pathlib import Path
import re
import sqlite3

from . import audit
from .events import Events
from .policy import agent_id, MODES
from .retrieval import norm


class WorkspaceView:
    """Read current policy without creating databases, schema, journals or events."""

    def __init__(self, directory):
        self.root = Path(directory).expanduser().absolute()
        self.file = self.root / "console.sqlite"

    def db(self):
        if self.root.is_symlink() or self.file.is_symlink():
            raise ValueError("invalid workspace")
        return sqlite3.connect(self.file.as_uri() + "?mode=ro", uri=True, timeout=3)

    def snapshot(self, agent):
        agent = agent_id(agent)
        with closing(self.db()) as db:
            db.execute("BEGIN")
            row = db.execute("SELECT enabled,revision FROM agents WHERE agent=?", (agent,)).fetchone()
            rules = dict(db.execute("SELECT name,mode FROM rules WHERE agent=?", (agent,)))
            return dict(enabled=bool(row[0]) if row else True, revision=row[1] if row else 0, rules=rules)


class Workspace(WorkspaceView):
    def __init__(self, directory):
        super().__init__(directory)
        if self.root.is_symlink():
            raise ValueError("workspace cannot be a symlink")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.events = Events(self.root)
        with closing(self.db()) as db:
            db.execute(audit.SCHEMA)
            db.executescript("""
              CREATE TABLE IF NOT EXISTS agents (
                agent TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1,
                bundle TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 0);
              CREATE TABLE IF NOT EXISTS rules (
                agent TEXT NOT NULL, name TEXT NOT NULL, mode TEXT NOT NULL,
                PRIMARY KEY (agent, name));
            """)

    def db(self):
        if self.file.is_symlink():
            raise ValueError("invalid console database")
        return sqlite3.connect(self.file, timeout=3)

    def agents(self):
        with closing(self.db()) as db:
            return {a: dict(enabled=bool(e), bundle=b, revision=r) for a, e, b, r in
                    db.execute("SELECT agent,enabled,bundle,revision FROM agents ORDER BY agent")}

    def register(self, name):
        if not isinstance(name, str) or not re.fullmatch("[a-z][a-z0-9_.-]{0,47}", name):
            raise ValueError("invalid agent")
        name = agent_id(name)
        with closing(self.db()) as db, db:
            db.execute("INSERT OR IGNORE INTO agents(agent) VALUES (?)", (name,))
        return name

    def change(self, agent, revision, *, changes=None, enabled=None, bundle=None):
        agent = agent_id(agent)
        if type(revision) is not int:
            raise ValueError("invalid revision")
        with closing(self.db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute("UPDATE agents SET revision=revision+1 WHERE agent=? AND revision=?",
                             (agent, revision))
            if cur.rowcount != 1:
                raise Conflict("state changed")
            if changes is not None:
                audit.changes(db,agent,revision+1,changes)
                for name, mode in changes.items():
                    name = norm(name)
                    if mode == "inherit":
                        db.execute("DELETE FROM rules WHERE agent=? AND name=?", (agent, name))
                    elif mode in MODES:
                        db.execute("INSERT OR REPLACE INTO rules VALUES (?,?,?)", (agent, name, mode))
                    else:
                        raise ValueError("invalid mode")
            if enabled is not None:
                if type(enabled) is not bool:
                    raise ValueError("invalid switch")
                audit.entry(db,agent,"resume" if enabled else "pause",revision=revision+1)
                db.execute("UPDATE agents SET enabled=? WHERE agent=?", (enabled, agent))
            if bundle is not None:
                audit.entry(db,agent,"stage",revision=revision+1)
                db.execute("UPDATE agents SET bundle=? WHERE agent=?", (bundle, agent))


class Conflict(ValueError):
    pass
