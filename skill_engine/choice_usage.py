"""Per-request v2 measurements. The history never contains a grant or its free text."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import re
import secrets
import sqlite3
import time

from .choice_store import DENIED, FOLLOWUP_BYTES
from .local_ipc import INITIAL_BYTES

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS choice_requests(
        event_id INTEGER PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
        delivery BLOB UNIQUE, bytes INTEGER, state TEXT, groups_json TEXT)""",
    """CREATE TABLE IF NOT EXISTS choice_reads(
        receipt BLOB PRIMARY KEY, event_id INTEGER REFERENCES choice_requests(event_id) ON DELETE CASCADE,
        task TEXT, slot INTEGER, ts REAL, part TEXT, parts TEXT, bytes INTEGER,
        proof BLOB, UNIQUE(event_id,task,slot,part))""",
    "CREATE INDEX IF NOT EXISTS reads_by_choice ON choice_reads(event_id)",
)


def _hash(key):
    return sha256(key.encode()).digest()


def metadata(group, options):
    """Only allowlisted identity fields, no summaries, paths or reference tokens."""
    candidates = []
    for idx, (option, item) in enumerate(zip(options, group["candidates"]), 1):
        status = "offered" if group["decision"] == "ambiguous" else group["decision"]
        if status == "select":
            status = "summary" if group["summary_bytes"] else "selected" if group["parts"] else "index_only"
        candidates.append(dict(slot=idx, skill=item["skill"], label=item["label"], mode=item["mode"],
                               status=status, implementation=option.implementation or option.stamp,
                               provider=option.provider, version=option.version, source_bytes=group.get("source_bytes", 0),
                               part_count=group.get("part_count", 0), feedback=""))
    return dict(id=group["id"], decision=group["decision"], reason=group["reason"], candidates=candidates,
                limited=group.get("limited", False),
                initial_bytes=group["bytes"], summary_bytes=group["summary_bytes"], parts=group["parts"])


def insert(db, event, groups, turn):
    size = sum(g["initial_bytes"] for g in groups)
    if not 0 <= size <= INITIAL_BYTES:
        raise ValueError("invalid initial context size")
    pending = bool(turn and size)
    db.execute("INSERT INTO choice_requests VALUES(?,?,?,?,?)",
               (event, _hash(turn) if pending else None, size, "pending" if pending else "returned",
                json.dumps(groups, ensure_ascii=False)))


def confirm_initial(db, delivery, size):
    return bool(db.execute("""UPDATE choice_requests SET state='verified'
        WHERE delivery=? AND bytes=? AND state='pending'""", (_hash(delivery), size)).rowcount)


def _find(groups, task, slot):
    for group in groups:
        if group["id"] == task:
            for item in group["candidates"]:
                if item["slot"] == slot:
                    return group, item
    raise PermissionError(DENIED)


def mark(state, grant, status, *, part=None, result=None):
    """Use the same SQLite transaction as the grant and shared budget."""
    event = state["event"]
    if not event:
        return
    db = state["db"]
    row = db.execute("SELECT groups_json FROM history.choice_requests WHERE event_id=?", (event,)).fetchone()
    if not row:
        raise PermissionError(DENIED)
    groups = json.loads(row[0])
    group, item = _find(groups, grant["task"], grant["slot"])
    if status == "budget":
        group["limited"] = True
    elif status == "blocked" and item["status"] == "selected":
        item["revoked"] = True
    else:
        item["status"] = status
    if status in ("selected", "declined", "index_only"):
        for other in group["candidates"]:
            if other != item and other["status"] == "offered":
                other["status"] = "declined" if status == "declined" else "unselected"
    if result is not None:
        if part == "start" and len(result["parts"]) < result["part_count"]:
            group["limited"] = True
        item.update(part_count=result["part_count"], source_bytes=result["source_bytes"])
        receipt = secrets.token_hex(16)
        db.execute("INSERT INTO history.choice_reads VALUES(?,?,?,?,?,?,?,?,?)",
                   (_hash(receipt), event, grant["task"], grant["slot"], time.time(), part,
                    json.dumps(result["parts"]), result["bytes"], _hash(receipt + result["context"])))
        result["receipt"] = receipt
    db.execute("UPDATE history.choice_requests SET groups_json=? WHERE event_id=?",
               (json.dumps(groups, ensure_ascii=False), event))


def confirm_read(path, receipt, context):
    """For trusted adapters observing the actual tool result. No writable public acknowledgement API."""
    if (path.parent.is_symlink() or path.is_symlink() or not path.is_file()
            or not isinstance(receipt, str) or not re.fullmatch("[a-f0-9]{32}", receipt)
            or not isinstance(context, str) or not 0 < len(context.encode()) <= FOLLOWUP_BYTES):
        return False
    with closing(sqlite3.connect(path.as_uri()+"?mode=rw", uri=True, timeout=.5)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        return bool(db.execute("""UPDATE choice_reads SET proof=NULL
            WHERE receipt=? AND bytes=? AND proof=?""",
            (_hash(receipt), len(context.encode()), _hash(receipt + context))).rowcount)


FIELDS = ("requests", "tasks", "candidates", "offered", "selected", "resident", "blocked", "declined",
          "initial_bytes", "summary_bytes", "source_bytes", "returned_bytes", "verified_bytes",
          "pending_bytes", "extra_bytes", "read_count", "index_bytes", "budget_limited", "saved_bytes",
          "initial_body_bytes", "select_bytes", "read_bytes", "unverified_reads", "omitted")


def _view(row, reads):
    groups = json.loads(row["groups_json"])
    state = row["state"]
    totals = Counter(dict.fromkeys(FIELDS, 0))
    totals.update(requests=1, tasks=len(groups), initial_bytes=row["bytes"])
    for g in groups:
        totals["omitted"] += g.get("omitted", 0)
        totals["summary_bytes"] += g["summary_bytes"]
        totals["candidates"] += len(g["candidates"])
        totals["offered"] += len(g["candidates"]) if g["decision"] == "ambiguous" else 0
        totals["blocked"] += int(g["decision"] == "blocked")
        totals["budget_limited"] += int(g.get("limited") or g["reason"] == "budget")
        if g["parts"]:
            totals["initial_body_bytes"] += g["initial_bytes"]
        elif g["decision"] == "select" and not g["summary_bytes"]:
            totals["index_bytes"] += g["initial_bytes"]
        for candidate in g["candidates"]:
            candidate.update(reads=[], verified_bytes=0, returned_bytes=0, pending_bytes=0)
            status = candidate["status"]
            totals["declined"] += int(status == "declined")
            totals["resident"] += int(status == "resident")
            totals["selected"] += int(status == "selected")
            totals["blocked"] += int(status == "blocked" or candidate.get("revoked", False))
            if status == "selected":
                totals["source_bytes"] += candidate["source_bytes"]
            if g["parts"]:
                candidate[state + "_bytes"] += g["initial_bytes"]
                totals[state + "_bytes"] += g["initial_bytes"]
    for read in reads:
        _, item = _find(groups, read["task"], read["slot"])
        amount = read["bytes"]
        kind = "verified" if read["verified"] else "returned"
        parts = json.loads(read["parts"])
        item["reads"].append(dict(part=read["part"], parts=parts, bytes=amount, ts=read["ts"], state=kind))
        totals.update(extra_bytes=amount, read_count=1)
        totals["unverified_reads"] += int(not read["verified"])
        totals["select_bytes" if read["part"] == "start" else "read_bytes"] += amount
        if parts:
            item[kind + "_bytes"] += amount
            totals[kind + "_bytes"] += amount
        else:
            totals["index_bytes"] += amount
    totals["saved_bytes"] = totals["source_bytes"] - totals["initial_bytes"] - totals["extra_bytes"]
    return dict(totals, groups=groups, initial_state=state)


def feedback(events, data):
    from .observations import LABELS
    if (set(data) != {"agent", "id", "task", "slot", "label"} or not isinstance(data["label"], str)
            or data["label"] not in LABELS | {""} or type(data["id"]) is not int
            or not 1 <= data["id"] < 2**63 or type(data["slot"]) is not int
            or not isinstance(data["agent"], str) or not isinstance(data["task"], str)):
        raise ValueError("invalid choice feedback")
    with closing(events._connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT groups_json FROM choice_requests JOIN events ON events.id=event_id
                            WHERE event_id=? AND agent=?""", (data["id"], data["agent"])).fetchone()
        if not row:
            raise ValueError("unknown choice")
        groups = json.loads(row[0])
        try:
            _, candidate = _find(groups, data["task"], data["slot"])
        except PermissionError as exc:
            raise ValueError("unknown choice") from exc
        candidate["feedback"] = data["label"]
        db.execute("UPDATE choice_requests SET groups_json=? WHERE event_id=?",
                   (json.dumps(groups,ensure_ascii=False),data["id"]))
    return {"ok":True}


def attach(db, rows):
    if not rows:
        return
    events = {row["id"]: row for row in rows}
    marks = ",".join("?" for _ in events)
    reads = {}
    for row in db.execute(f"""SELECT event_id,task,slot,ts,part,parts,bytes,proof IS NULL AS verified
            FROM choice_reads WHERE event_id IN ({marks}) ORDER BY ts""", tuple(events)):
        reads.setdefault(row["event_id"], []).append(row)
    for row in db.execute(f"SELECT * FROM choice_requests WHERE event_id IN ({marks})", tuple(events)):
        event = row["event_id"]
        events[event]["cooperation"] = _view(row, reads.get(event, ()))


def summaries(db, where, params):
    totals = Counter(dict.fromkeys(FIELDS, 0))
    cursor = db.execute("SELECT id FROM events JOIN choice_requests ON events.id=choice_requests.event_id" +
                        (where.replace("bytes>", "events.bytes>") if where else ""), params)
    while batch := cursor.fetchmany(200):
        rows = [dict(id=row[0]) for row in batch]
        attach(db, rows)
        for row in rows:
            totals.update({k: row["cooperation"][k] for k in FIELDS})
    return dict(totals)
