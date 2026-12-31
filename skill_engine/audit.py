"""Bounded history of successful administrative changes. Never store route text or paths."""

from contextlib import closing
import time

SCHEMA = """CREATE TABLE IF NOT EXISTS audit (
   id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL,
   agent TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL,
   count INTEGER NOT NULL, revision TEXT NOT NULL, detail TEXT NOT NULL)"""


def entry(db, agent, action, target="", *, count=1, revision="", detail=""):
    if "/" in target or "\\" in target or "\0" in target or len(target) > 140:
        target = ""
    db.execute(
        """INSERT INTO audit(ts,agent,action,target,count,revision,detail)
                  VALUES(?,?,?,?,?,?,?)""",
        (time.time(), agent, action, target, count, str(revision), detail),
    )
    db.execute("DELETE FROM audit WHERE id<=(SELECT id FROM audit ORDER BY id DESC LIMIT 1 OFFSET 1999)")


def changes(db, agent, revision, updates):
    for name, mode in updates.items():
        entry(db, agent, "policy", name, revision=revision, detail=mode)


def page(work, data):
    if set(data) - {"agent", "limit", "offset"}:
        raise ValueError("invalid audit parameters")
    limit, offset = data.get("limit", 50), data.get("offset", 0)
    if type(limit) is not int or type(offset) is not int or not 1 <= limit <= 200 or not 0 <= offset <= 2000:
        raise ValueError("invalid audit range")
    agent = data.get("agent", "")
    if not isinstance(agent, str):
        raise ValueError("invalid agent")
    where = " WHERE agent IN (?, '*')" if agent else ""
    params = [agent] if agent else []
    with closing(work.db()) as db:
        import sqlite3

        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        total = db.execute("SELECT count(*) FROM audit" + where, params).fetchone()[0]
        items = db.execute(
            "SELECT * FROM audit" + where + " ORDER BY id DESC LIMIT ? OFFSET ?", [*params, limit, offset]
        )
        return dict(total=total, items=[dict(x) for x in items])
