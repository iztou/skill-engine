"""Per-turn measurements. A missing read alone says nothing about necessity."""
from collections import Counter
from contextlib import closing
import json
import re
from time import time

from .events import _integer, _text

SCHEMA = """CREATE TABLE IF NOT EXISTS hybrid_checks (
 initial INTEGER PRIMARY KEY REFERENCES hybrid_events(id) ON DELETE CASCADE,
 batch TEXT NOT NULL, expected TEXT, passed INTEGER, evidence TEXT NOT NULL,
 elapsed REAL, tokens INTEGER, baseline_ms REAL, baseline_tokens INTEGER,
 checks INTEGER, failures INTEGER, prior INTEGER)"""
STATES = ("pending", "unneeded", "first", "cached", "missing", "extra", "context")


def _targets(expected):
    if expected is None:
        return None
    if not isinstance(expected, list) or len(expected) > 32:
        raise ValueError("expected skill list")
    for name in expected:
        if not isinstance(name, str) or not re.fullmatch(
                r"[\w.:+-]{1,128}(?:@[\w ./+()-]{1,100})?", name):
            raise ValueError("invalid skill or variant")
    return json.dumps(list(dict.fromkeys(expected)), ensure_ascii=False)


def save(events, *, initial, batch, expected, passed, evidence="manual", elapsed=None,
         tokens=None, baseline_ms=None, baseline_tokens=None, checks=None, failures=None, prior=None):
    _integer(initial, 1, 2**63-1)
    _text(batch)
    targets = _targets(expected)
    if passed is not None and type(passed) is not bool:
        raise ValueError("invalid verdict")
    if evidence not in ("manual", "executable"):
        raise ValueError("unknown evidence")
    if evidence == "executable":
        _integer(checks, 1, 1000000)
        _integer(failures, 0, checks)
        if passed != (failures == 0):
            raise ValueError("verdict inconsistent with checks")
    elif any(v is not None for v in (elapsed, tokens, baseline_ms, baseline_tokens, checks, failures, prior)):
        raise ValueError("manual evaluation cannot supply benchmark data")
    for v in (elapsed, baseline_ms):
        if v is not None and (type(v) not in (int, float) or not 0 <= v <= 86400000):
            raise ValueError("invalid duration")
    for v in (tokens, baseline_tokens):
        if v is not None:
            _integer(v, 0, 10**10)
    with closing(events._connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(SCHEMA)
        start = db.execute("SELECT agent FROM hybrid_events WHERE id=? AND batch=? AND action='initial'",
                           (initial, batch)).fetchone()
        if not start:
            raise ValueError("unknown turn")
        if prior is not None:
            _integer(prior, 1, initial - 1)
            # The executable runner attests same conversation and visible content.
            # Never infer that two consecutive rows are from the same thread.
            earlier = db.execute("""SELECT r.skill, r.label FROM hybrid_events i JOIN hybrid_events r
                 ON i.agent=r.agent AND i.batch=r.batch WHERE i.id=? AND i.agent=? AND
                 i.action='initial' AND r.action='load_skill' AND r.failed=0 AND r.parts!=''
                 AND r.saved=0 AND r.id < ?""", (prior, start[0], initial))
            available = {value for name, label in earlier for value in (name, name+"@"+label)}
            if not expected or not set(expected) <= available:
                raise ValueError("no prior delivery for this target")
        old = db.execute("SELECT evidence FROM hybrid_checks WHERE initial=?", (initial,)).fetchone()
        if old and old[0] == "executable" and evidence == "manual":
            raise PermissionError("preserve recorded tests")
        db.execute("INSERT OR REPLACE INTO hybrid_checks VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   (initial, batch, targets, passed, evidence, elapsed, tokens, baseline_ms,
                    baseline_tokens, checks, failures, prior))
    return {"saved": True}


def classify(turn, operations):
    # Outlines, failed requests and duplicate notices did not deliver a new body.
    reads = [x for x in operations if x["action"] == "load_skill" and not x["failed"]
             and x["parts"] and not x["saved"]]
    names = list(dict.fromkeys(x["skill"] for x in reads))
    received = set(names) | {x["skill"]+"@"+x["label"] for x in reads if x["label"]}
    wanted = turn["expected"]
    missing = [s for s in (wanted or []) if s not in received]
    hits = sum(x["cached"] for x in reads)
    first = len(reads) - hits
    # Only a repeat of the same guide and version in a single turn is
    # observable as a reuse opportunity without persisting session identities.
    seen = set()
    repeats = repeat_hits = 0
    for read in reads:
        target = (read["skill"], read["label"])
        if target in seen:
            repeats += 1
            repeat_hits += read["cached"]
        seen.add(target)
    if turn["prior"] and not reads and turn["passed"] == 1:
        state = "context"
        missing = []
    elif missing:
        state = "missing"
    elif wanted == [] and reads:
        state = "extra"
    elif reads:
        state = "first" if first else "cached"
    elif wanted == [] and turn["passed"] == 1:
        state = "unneeded"
    else:
        state = "pending"
    turn.update(state=state, missing=missing, loaded=names, first=first, cached=hits,
                repeats=repeats, repeat_hits=repeat_hits,
                read_count=len(reads), engine_ms=round(sum(x["elapsed"] for x in operations), 2),
                returned=sum(x["bytes"] for x in operations))
    return turn


def stats(turns):
    counts = Counter(t["state"] for t in turns)
    total = len(turns)
    judged = [t for t in turns if t["passed"] is not None]
    needed = [t for t in turns if t["expected"] and t["state"] != "context"]
    native = [t for t in turns if t["expected"] == []]
    reads = sum(t["read_count"] for t in turns)
    hits = sum(t["cached"] for t in turns)
    def delta(field, base):
        values = [t[field]-t[base] for t in turns if t[field] is not None and t[base] is not None]
        return dict(n=len(values), mean=round(sum(values)/len(values), 2) if values else None)
    return dict(total=total, counts=dict(counts), judged=len(judged), passed=sum(t["passed"] for t in judged),
                needed=len(needed), native=len(native), hits=hits, reads=reads,
                repeats=sum(t["repeats"] for t in turns), repeat_hits=sum(t["repeat_hits"] for t in turns),
                triggered=sum(t["read_count"] > 0 for t in turns),
                delta_tokens=delta("tokens", "baseline_tokens"), delta_ms=delta("elapsed", "baseline_ms"))


def page(events, *, agent="", days=7, offset=0, limit=15, state="", evidence=""):
    _integer(days, 1, 365)
    _integer(offset, 0, 10000)
    _integer(limit, 1, 100)
    if state and state not in STATES or evidence not in ("", "manual", "executable", "unknown"):
        raise ValueError("invalid filter")
    where = " WHERE ts>=?"
    params = [time()-days*86400]
    if _text(agent):
        where += " AND agent=?"
        params.append(agent)
    with closing(events._connect()) as db:
        db.execute("BEGIN")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        checks = {}
        if "hybrid_checks" in tables:
            checks = {r["initial"]: dict(r) for r in db.execute("SELECT * FROM hybrid_checks")}
        groups = {}
        if "hybrid_events" in tables:
            for x in db.execute("SELECT * FROM hybrid_events"+where+" ORDER BY id", params):
                k = (x["agent"], x["batch"])
                if x["action"] == "initial":
                    groups[k] = [x]
                elif k in groups:
                    groups[k].append(x)
    turns = []
    for (who, batch), rows in reversed(groups.items()):
        start = rows[0]
        mark = checks.get(start["id"], {})
        source = mark.get("evidence", "unknown")
        if evidence and evidence != source:
            continue
        turn = dict(initial=start["id"], ts=start["ts"], agent=who, batch=batch, evidence=source,
                    expected=json.loads(mark.get("expected") or "null"))
        for field in ("passed", "elapsed", "tokens", "baseline_ms", "baseline_tokens", "checks", "failures", "prior"):
            turn[field] = mark.get(field)
        turns.append(classify(turn, rows))
    selected = [t for t in turns if not state or t["state"] == state]
    return dict(stats=stats(turns), total=len(selected), items=selected[offset:offset+limit])
