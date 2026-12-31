"""Context byte counts linked to a route. No prompt, body, title or usable guide reference."""
from collections import Counter
from hashlib import sha256
import json
import re
import sqlite3
import time
from contextlib import closing

from .local_ipc import INITIAL_BYTES

# This extends existing workspaces without changing the original events table.
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS context_usage (
       event_id INTEGER PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
       trace_hash BLOB UNIQUE, guide_hash BLOB, delivery_hash BLOB UNIQUE, label TEXT NOT NULL,
       injected_bytes INTEGER NOT NULL, baseline_bytes INTEGER NOT NULL, legacy_bytes INTEGER NOT NULL,
       part_count INTEGER NOT NULL, initial_parts TEXT NOT NULL,
       extra_count INTEGER NOT NULL DEFAULT 0, extra_bytes INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS context_reads (
       id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES context_usage(event_id) ON DELETE CASCADE,
       ts REAL NOT NULL, part TEXT NOT NULL, bytes INTEGER NOT NULL, receipt_hash BLOB NOT NULL,
       UNIQUE(event_id,receipt_hash))""",
    "CREATE INDEX IF NOT EXISTS reads_by_route ON context_reads(event_id,id)",
    """CREATE TABLE IF NOT EXISTS context_turns (
       event_id INTEGER PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
       join_key BLOB NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS turn_key ON context_turns(join_key)",
    """CREATE TABLE IF NOT EXISTS context_links (
       read_id INTEGER PRIMARY KEY REFERENCES context_reads(id) ON DELETE CASCADE,
       turn_event INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE)""",
    "CREATE INDEX IF NOT EXISTS reads_by_turn ON context_links(turn_event)",
    """CREATE TABLE IF NOT EXISTS context_returns (
       event_id INTEGER PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
       ref_hash BLOB UNIQUE, returned_bytes INTEGER NOT NULL,
       part_count INTEGER NOT NULL, initial_parts TEXT NOT NULL,
       extra_count INTEGER NOT NULL DEFAULT 0, extra_bytes INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS context_return_reads (
       id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES context_returns(event_id) ON DELETE CASCADE,
       ts REAL NOT NULL, part TEXT NOT NULL, bytes INTEGER NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS returns_by_route ON context_return_reads(event_id,id)",
)
FILTERS = {
    "cooperative": "id IN (SELECT event_id FROM choice_requests)",
    "measured": "id IN (SELECT event_id FROM context_usage WHERE delivery_hash IS NULL)",
    "segmented": "id IN (SELECT event_id FROM context_usage WHERE delivery_hash IS NULL AND part_count>0)",
    "full": "id IN (SELECT event_id FROM context_usage WHERE delivery_hash IS NULL AND part_count=0)",
    "extra": "id IN (SELECT event_id FROM context_usage WHERE delivery_hash IS NULL AND extra_count>0)",
    "returned": "id IN (SELECT event_id FROM context_returns)",
    "unmeasured": ("bytes>0 AND id NOT IN (SELECT event_id FROM context_usage WHERE delivery_hash IS NULL)"
                   " AND id NOT IN (SELECT event_id FROM context_returns)"),
    "over": "id IN (SELECT event_id FROM context_usage WHERE delivery_hash IS NULL AND injected_bytes+extra_bytes>baseline_bytes)",
}
FIELDS = ("injected_bytes", "baseline_bytes", "legacy_bytes", "extra_count", "extra_bytes")
COLUMNS = "event_id,label,part_count,initial_parts," + ",".join(FIELDS)


def digest(key):
    return sha256(key.encode("ascii")).digest()


def _check(value, maximum, minimum=0):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("invalid context size or part")
    return value


def insert(db, event_id, usage, label):
    parts = _check(usage["part_count"], 100_000)
    chosen = usage["initial_parts"]
    if not isinstance(chosen, list) or len(chosen) > 2:
        raise ValueError("invalid selected parts")
    for n in chosen:
        _check(n, parts, 1)
    if chosen != sorted(set(chosen)):
        raise ValueError("unexpected part order")
    trace = usage["trace"]
    if parts:
        if not isinstance(trace, str) or not re.fullmatch("[0-9a-f]{64}", trace):
            raise ValueError("invalid trace")
    elif trace != "":
        raise ValueError("unexpected trace for a full guide")
    size = _check(usage["injected_bytes"], INITIAL_BYTES, 1)
    baseline = _check(usage["baseline_bytes"], 256 * 1024, 1)
    legacy = _check(usage["legacy_bytes"], min(baseline, 12000), 1)
    if not parts and not (size == baseline == legacy):
        raise ValueError("full context size mismatch")
    delivery = usage.get("delivery")
    if delivery is not None and (not isinstance(delivery, str) or not re.fullmatch("[0-9a-f]{32}", delivery)):
        raise ValueError("invalid delivery key")
    db.execute("""INSERT INTO context_usage
        (event_id,trace_hash,guide_hash,delivery_hash,label,injected_bytes,baseline_bytes,legacy_bytes,
         part_count,initial_parts) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (event_id, digest(trace) if parts else None, digest(trace[:40]) if parts else None,
         digest(delivery) if delivery else None, label, size, baseline, legacy, parts, json.dumps(chosen)))


def confirm(path, delivery, size):
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        return False
    with closing(sqlite3.connect(path.as_uri()+"?mode=rw", uri=True, timeout=.45)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("""UPDATE context_usage SET delivery_hash=NULL
            WHERE delivery_hash=? AND injected_bytes=?""", (digest(delivery), size)).rowcount:
            return True
        from .choice_usage import confirm_initial
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='choice_requests'").fetchone():
            return confirm_initial(db, delivery, size)
        return False


def join_turn(db, event_id, turn):
    if not isinstance(turn, str) or not re.fullmatch("[0-9a-f]{32}", turn):
        raise ValueError("invalid turn")
    db.execute("INSERT INTO context_turns VALUES (?,?)", (event_id, digest(turn)))


def record_read(db, trace, part, size, receipt, *, turn=None):
    """One idempotent receipt per successful command, including repeat reads and indexes."""
    if (not isinstance(trace, str) or not re.fullmatch("[0-9a-f]{64}", trace)
            or not isinstance(receipt, str) or not re.fullmatch("[0-9a-f]{32}", receipt)
            or not isinstance(part, str) or not re.fullmatch(r"index|(?:index:)?[1-9][0-9]{0,5}", part)):
        raise ValueError("invalid context receipt")
    _check(size, 8192, 1)
    db.execute("BEGIN IMMEDIATE")
    parent = db.execute("SELECT event_id,part_count FROM context_usage WHERE trace_hash=? AND delivery_hash IS NULL",
                        (digest(trace),)).fetchone()
    if not parent:
        return False  # untracked or aged out
    if part != "index" and int(part.split(":")[-1]) > parent[1]:
        raise ValueError("invalid part for this route")
    row = db.execute("""INSERT INTO context_reads(event_id,ts,part,bytes,receipt_hash)
                        VALUES (?,?,?,?,?) ON CONFLICT(event_id,receipt_hash) DO NOTHING""",
                     (parent[0], time.time(), part, size, digest(receipt)))
    if row.rowcount:
        # The receipt belongs to its first route. Link the later question only on an
        # exact match, never to the latest route or most recently used guide.
        if turn:
            links = db.execute("SELECT event_id FROM context_turns WHERE join_key=? LIMIT 2",
                               (digest(turn),)).fetchall()
            if len(links) == 1 and links[0][0] > parent[0]:
                db.execute("INSERT INTO context_links VALUES (?,?)", (row.lastrowid, links[0][0]))
        db.execute("""UPDATE context_usage SET extra_count=extra_count+1, extra_bytes=extra_bytes+?
                      WHERE event_id=?""", (size, parent[0]))
    return True


def write_receipt(path, trace, part, size, receipt, *, turn=None):
    """An existing event database only. Do not create a workspace from a read command."""
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        return False
    with closing(sqlite3.connect(path.as_uri()+"?mode=rw", uri=True, timeout=.35)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        return record_read(db, trace, part, size, receipt, turn=turn)


def _metrics(values):
    data = {key: values[key] for key in (*FIELDS, "source_bytes")}
    total = data["injected_bytes"] + data["extra_bytes"]
    saved = data["baseline_bytes"] - total
    rate = round(100 * saved / data["baseline_bytes"], 2) if data["baseline_bytes"] else None
    data.update(total_bytes=total, saved_bytes=saved, saved_pct=rate,
                legacy_saved_bytes=data["legacy_bytes"]-total)
    return data


def attach(db, items):
    if not items:
        return
    lookup = {item["id"]: item for item in items}
    marks = ",".join("?" for _ in items)
    for row in db.execute(f"SELECT {COLUMNS} FROM context_usage WHERE delivery_hash IS NULL AND event_id IN ({marks})", tuple(lookup)):
        item = lookup[row["event_id"]]
        data = _metrics({**row, "source_bytes": item["bytes"]})
        item["delivery"] = "confirmed"
        item["usage"] = dict(data, label=row["label"], part_count=row["part_count"],
                             initial_parts=json.loads(row["initial_parts"]), reads=[])
    attach_returns(db, lookup, marks)
    # Avoid unbounded detail responses. Totals always include every receipt.
    sql = f"""SELECT event_id,part,ts,bytes,turn_event FROM (
              SELECT id,event_id,part,ts,bytes,row_number() OVER
              (PARTITION BY event_id ORDER BY id DESC) AS rn FROM context_reads
              WHERE event_id IN ({marks})) LEFT JOIN context_links ON read_id=id
              WHERE rn<=128 ORDER BY id"""
    for read in db.execute(sql, tuple(lookup)):
        lookup[read["event_id"]]["usage"]["reads"].append(
            {key: read[key] for key in ("part", "ts", "bytes", "turn_event")})
    sql = f"""SELECT l.turn_event,r.event_id,r.part,r.bytes,e.skill,u.label
              FROM context_links l JOIN context_reads r ON r.id=l.read_id
              JOIN events e ON e.id=r.event_id JOIN context_usage u ON u.event_id=e.id
              WHERE l.turn_event IN ({marks}) ORDER BY r.id"""
    for linked in db.execute(sql, tuple(lookup)):
        item = lookup[linked["turn_event"]]
        parent = item.setdefault("continued", [])
        if len(parent) < 128:
            parent.append({k:linked[k] for k in ("event_id","part","bytes","skill","label")})


def summaries(db, where, params):
    # Date filters follow the route, not the wall-clock time of a later read.
    # Sum once per route. A join to individual reads would inflate hit counts.
    sql = """SELECT skill,provider,label,COUNT(*) AS count,SUM(part_count>0) AS segmented,
             SUM(bytes) AS source_bytes,""" + ",".join(f"SUM({k}) AS {k}" for k in FIELDS) + """
             FROM events JOIN context_usage ON events.id=context_usage.event_id AND delivery_hash IS NULL""" + where + """
             GROUP BY skill,provider,label ORDER BY skill,provider,label"""
    groups, totals = [], Counter()
    for row in db.execute(sql, params):
        totals.update({k: row[k] for k in ("count", "segmented", "source_bytes", *FIELDS)})
        groups.append(dict(_metrics(row), name=row["skill"], provider=row["provider"], label=row["label"],
                           count=row["count"], segmented=row["segmented"]))
    groups.sort(key=lambda r: -r["total_bytes"])
    output = db.execute("""SELECT COUNT(*) AS returned_count, COALESCE(SUM(bytes>0),0) AS returned_with_source,
            COALESCE(SUM(returned_bytes),0) AS returned_bytes, COALESCE(SUM(extra_count),0) AS returned_extra_count,
            COALESCE(SUM(extra_bytes),0) AS returned_extra_bytes
            FROM events JOIN context_returns ON events.id=context_returns.event_id""" + where, params).fetchone()
    return dict(_metrics(totals), count=totals["count"], segmented=totals["segmented"], skills=groups, **dict(output))


def insert_return(db, event_id, returned):
    """Record service output without promoting it to a verified host injection."""
    ref = returned.get("reference")
    count = _check(returned.get("count", 0), 100_000)
    parts = returned.get("initial_parts", [])
    if (not isinstance(parts, list) or len(parts) > 2 or sorted(set(parts)) != parts
            or bool(count) != bool(ref) or (ref and not re.fullmatch(r"s1-[0-9a-f]{72}", ref))):
        raise ValueError("invalid returned context")
    for n in parts:
        _check(n, count, 1)
    db.execute("""INSERT INTO context_returns
        (event_id,ref_hash,returned_bytes,part_count,initial_parts) VALUES (?,?,?,?,?)""",
        (event_id, digest(ref) if ref else None, _check(returned["bytes"], 256*1024, 1),count,json.dumps(parts)))


def return_read(path, reference, part, size):
    """Link successful transport reads to the originating output, never to a later route."""
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        return
    with closing(sqlite3.connect(path.as_uri()+"?mode=rw", uri=True, timeout=.35)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT event_id FROM context_returns WHERE ref_hash=?", (digest(reference),)).fetchone()
        if not row:
            return
        db.execute("""UPDATE context_returns SET extra_count=extra_count+1,extra_bytes=extra_bytes+?
                      WHERE event_id=?""", (size, row[0]))
        db.execute("INSERT INTO context_return_reads(event_id,ts,part,bytes) VALUES (?,?,?,?)",
                   (row[0], time.time(), part, size))
        db.execute("""DELETE FROM context_return_reads WHERE event_id=? AND id<=(
                   SELECT id FROM context_return_reads WHERE event_id=? ORDER BY id DESC LIMIT 1 OFFSET 128)""",
                   (row[0],row[0]))


def attach_returns(db, lookup, marks):
    for row in db.execute(f"SELECT * FROM context_returns WHERE event_id IN ({marks})", tuple(lookup)):
        item = lookup[row["event_id"]]
        item["delivery"] = "returned"
        item["returned"] = dict(bytes=row["returned_bytes"], part_count=row["part_count"],
                                initial_parts=json.loads(row["initial_parts"]), extra_count=row["extra_count"],
                                extra_bytes=row["extra_bytes"], reads=[])
    sql = f"SELECT event_id,part,ts,bytes FROM context_return_reads WHERE event_id IN ({marks}) ORDER BY id"
    for read in db.execute(sql, tuple(lookup)):
        lookup[read["event_id"]]["returned"]["reads"].append({k:read[k] for k in ("part","ts","bytes")})
