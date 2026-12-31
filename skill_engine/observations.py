"""Opt-in feedback and traffic classes. No free-form text, prompts or guide bodies."""

from contextlib import closing
import time

LABELS = {"correct", "wrong", "should_skip", "missed"}
TRAFFIC = {
    "debug": "source='debug'",
    "unknown": "source!='debug' AND id IN (SELECT event_id FROM event_flags WHERE traffic='unknown')",
    "test": "source!='debug' AND id IN (SELECT event_id FROM event_flags WHERE traffic='test')",
    "normal": "source!='debug' AND id NOT IN (SELECT event_id FROM event_flags WHERE traffic!='normal')",
}


def initialize(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='event_flags'").fetchone():
        if "critical" not in {r[1] for r in db.execute("PRAGMA table_info(event_flags)")}:
            db.execute("ALTER TABLE event_flags ADD COLUMN critical INTEGER NOT NULL DEFAULT 0")
        return
    db.execute("""CREATE TABLE event_flags(
       event_id INTEGER PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
       feedback TEXT NOT NULL DEFAULT '', expected TEXT NOT NULL DEFAULT '',
       traffic TEXT NOT NULL DEFAULT 'normal', updated REAL NOT NULL DEFAULT 0,
       critical INTEGER NOT NULL DEFAULT 0)""")
    # History from before test marking may contain instrumented trials. Keep it
    # visible, but don't let it unlock recommendations without explicit review.
    db.execute("""INSERT INTO event_flags(event_id,traffic)
                  SELECT id,'unknown' FROM events WHERE source!='debug'""")


def condition(where, params, traffic="", feedback=""):
    if not isinstance(traffic, str) or not isinstance(feedback, str):
        raise ValueError("invalid observation filter")

    def add(sql):
        return where + (" AND " if where else " WHERE ") + "(" + sql + ")"

    if traffic:
        if traffic not in TRAFFIC:
            raise ValueError("invalid traffic filter")
        where = add(TRAFFIC[traffic])
    if feedback:
        if feedback not in LABELS:
            raise ValueError("invalid feedback filter")
        where = add("id IN (SELECT event_id FROM event_flags WHERE feedback=?)")
        params.append(feedback)
    return where


def attach(db, items):
    if not items:
        return
    indexed = {x["id"]: x for x in items}
    for x in items:
        x.update(
            feedback="", expected="", critical=False, traffic="debug" if x["source"] == "debug" else "normal"
        )
    marks = ",".join("?" for _ in indexed)
    for flag in db.execute(f"SELECT * FROM event_flags WHERE event_id IN ({marks})", tuple(indexed)):
        item = indexed[flag["event_id"]]
        item.update(critical=bool(flag["critical"]), feedback=flag["feedback"], expected=flag["expected"])
        if item["source"] != "debug":
            item["traffic"] = flag["traffic"]


def annotate(console, action, data):
    agent = data["agent"]
    if action == "feedback":
        ids = [data["id"]]
        if set(data) - {"agent", "id", "label", "expected", "traffic", "critical"} or data[
            "label"
        ] not in LABELS | {""}:
            raise ValueError("invalid feedback")
        if "traffic" in data and data["traffic"] not in {"test", "normal", "unknown"}:
            raise ValueError("invalid traffic")
        if "critical" in data and type(data["critical"]) is not bool:
            raise ValueError("invalid criticality")
        expected = data.get("expected", "")
        if not isinstance(expected, str):
            raise ValueError("invalid expectation")
        if expected and (
            data["label"] not in {"missed", "wrong"}
            or expected not in {i["name"] for i in console.skills(agent)["items"]}
        ):
            raise ValueError("expected an existing skill")
    elif action == "mark_traffic":
        if set(data) != {"agent", "ids", "traffic"} or data["traffic"] not in {"test", "normal", "unknown"}:
            raise ValueError("invalid traffic")
        ids = data["ids"]
    else:
        raise ValueError("unknown annotation")
    if (
        not isinstance(ids, list)
        or not 1 <= len(ids) <= 200
        or any(type(i) is not int or not 1 <= i <= 2**63 - 1 for i in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("invalid event ids")
    with closing(console.work.events._connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        marks = ",".join("?" for _ in ids)
        rows = db.execute(f"SELECT agent,source FROM events WHERE id IN ({marks})", ids).fetchall()
        if len(rows) != len(ids) or any(
            r["agent"] != agent or (r["source"] == "debug" and "traffic" in data) for r in rows
        ):
            raise ValueError("unknown event or scope")
        now = time.time()
        if action == "feedback":
            db.execute(
                """INSERT INTO event_flags(event_id,feedback,expected,updated) VALUES(?,?,?,?)
                ON CONFLICT(event_id) DO UPDATE SET feedback=excluded.feedback,
                expected=excluded.expected, updated=excluded.updated""",
                (ids[0], data["label"], expected, now),
            )
            if "critical" in data:
                db.execute("UPDATE event_flags SET critical=? WHERE event_id=?", (data["critical"], ids[0]))
        if "traffic" in data:
            db.executemany(
                """INSERT INTO event_flags(event_id,traffic,updated) VALUES(?,?,?)
                ON CONFLICT(event_id) DO UPDATE SET traffic=excluded.traffic,updated=excluded.updated""",
                [(i, data["traffic"], now) for i in ids],
            )
    return dict(ok=True, count=len(ids))
