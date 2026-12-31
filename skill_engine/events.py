"""Local route telemetry. Store a fixed allowlist of metadata, never request bodies."""
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta
import math
from pathlib import Path
import sqlite3
import time

from . import usage as context_usage
from . import choice_usage, observations

KEEP = 10_000
HITS = {"select", "resident"}
DECISIONS = HITS | {"none", "blocked", "ambiguous"}


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"expected integer between {low} and {high}")
    return value


def _text(value):
    if not isinstance(value, str) or len(value) > 256 or "\x00" in value:
        raise ValueError("invalid event metadata")
    return value


def _number(value, minimum=0):
    if type(value) not in (float, int) or not minimum <= value <= 1e15:
        raise ValueError("invalid event metric")
    return value


def _filters(days, today, agent, source, decision="", skill=""):
    _integer(days, 0, 365)
    fields = {"agent": agent, "source": source, "decision": decision, "skill": skill}
    clauses, values = [], []
    for name, value in fields.items():
        if _text(value):
            if name == "skill":
                clauses.append("""(skill=? OR id IN (
                    SELECT event_id FROM choice_requests, json_each(groups_json) g,
                    json_each(g.value, '$.candidates') c WHERE json_extract(c.value, '$.skill')=?))""")
                values.extend([value, value])
            else:
                clauses.append(name + " = ?")
                values.append(value)
    if days:
        start = today - timedelta(days=days - 1)
        clauses.append("ts >= ? AND ts < ?")
        for boundary in (start, today + timedelta(days=1)):
            values.append(datetime.combine(boundary, datetime.min.time()).timestamp())
    return (" WHERE " + " AND ".join(clauses) if clauses else ""), values


def _ranked(counts):
    return [{"name": key, "count": counts[key]} for key in sorted(counts, key=lambda k: (-counts[k], k))]


class Events:
    def __init__(self, directory: Path):
        directory = Path(directory)
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = directory / "events.sqlite"
        try:
            self.path.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            pass
        with closing(self._connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL,
                agent TEXT NOT NULL, source TEXT NOT NULL, decision TEXT NOT NULL,
                reason TEXT NOT NULL, skill TEXT NOT NULL, score REAL,
                elapsed_ms REAL NOT NULL, query_chars INTEGER NOT NULL,
                bytes INTEGER NOT NULL, retrieval TEXT NOT NULL
            )""")

            with db:
                db.execute("BEGIN IMMEDIATE")
                columns = {row[1] for row in db.execute("PRAGMA table_info(events)")}
                for column in ("origin_kind", "provider", "version"):
                    if column not in columns:
                        db.execute(f"ALTER TABLE events ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")

                observations.initialize(db)
                for statement in (*context_usage.SCHEMA, *choice_usage.SCHEMA):
                    db.execute(statement)

    def _connect(self):
        if self.path.is_symlink() or not self.path.is_file():
            raise ValueError("events.sqlite must be a regular file")
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def add(self, agent, source, result, elapsed_ms, query, *, usage=None, turn=None, returned=None):
        decision = _text(result["decision"])
        if decision not in DECISIONS or not isinstance(query, str):
            raise ValueError("invalid route event")
        skill = _text(result.get("selected", "")) if decision in HITS else ""
        matches = result.get("matches") or []
        score = matches[0].get("score") if matches and decision != "blocked" else None
        if score is not None:
            _number(score, -100)  # A weak lexical match can have negative cosine similarity.
        size = (result.get("document") or {}).get("bytes", 0) if decision == "select" else 0
        origin = result.get("origin", {}) if decision in HITS else {}
        row = (time.time(), _text(agent), _text(source), decision,
               _text(result.get("reason", "")), skill, score, round(_number(elapsed_ms), 3),
               len(query), _integer(size, 0, 2**31 - 1), _text(result.get("retrieval", "")),
               *(_text(origin.get(k, "")) for k in ("kind", "provider", "version")))
        with closing(self._connect()) as db, db:
            event = db.execute("""INSERT INTO events
                (ts,agent,source,decision,reason,skill,score,elapsed_ms,query_chars,bytes,retrieval,
                 origin_kind,provider,version)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", row)
            if turn and agent == "codex" and source == "desktop":
                context_usage.join_turn(db, event.lastrowid, turn)
            if "_choices" in result:
                choice_usage.insert(db, event.lastrowid, result["_choices"], turn)
            if returned is not None:
                if usage is not None or decision != "select":
                    raise ValueError("invalid context return")
                context_usage.insert_return(db, event.lastrowid, returned)
            if usage is not None:
                if (agent, source, decision) != ("codex", "desktop", "select") or not size:
                    raise ValueError("unexpected context measurement")
                context_usage.insert(db, event.lastrowid, usage, _text(origin.get("label", "")))
            db.execute("""DELETE FROM events WHERE id <=
                (SELECT id FROM events ORDER BY id DESC LIMIT 1 OFFSET ?)""", (KEEP,))

            return event.lastrowid

    def add_read(self, trace, part, size, receipt):
        with closing(self._connect()) as db, db:
            return context_usage.record_read(db, trace, part, size, receipt)

    def page(self, agent="", source="", decision="", skill="", days=0, offset=0, limit=30,
             loading="", label="", provider=None, traffic="", feedback=""):
        _integer(limit, 1, 200)
        _integer(offset, 0, 2**31 - 1)
        today = datetime.fromtimestamp(time.time()).date()
        where, params = _filters(days, today, agent, source, decision, skill)
        where = observations.condition(where, params, traffic, feedback)
        if _text(loading):
            if loading not in context_usage.FILTERS:
                raise ValueError("invalid context filter")
            where += (" AND " if where else " WHERE ") + context_usage.FILTERS[loading]
        # A chart group has an exact provider and label, even if either is empty.
        if provider is not None:
            where += (" AND " if where else " WHERE ") + "provider=?"
            params.append(_text(provider))
        if _text(label) or provider is not None:
            where += (" AND " if where else " WHERE ") + "id IN (SELECT event_id FROM context_usage WHERE delivery_hash IS NULL AND label=?)"
            params.append(label)
        with closing(self._connect()) as db, db:
            # The count and the page must represent the same snapshot during concurrent writes.
            db.execute("BEGIN")
            total = db.execute("SELECT COUNT(*) FROM events" + where, params).fetchone()[0]
            items = db.execute("SELECT * FROM events" + where + " ORDER BY id DESC LIMIT ? OFFSET ?",
                               [*params, limit, offset])
            rows = [dict(row) for row in items]
            observations.attach(db, rows)
            context_usage.attach(db, rows)
            choice_usage.attach(db, rows)
            return {"total": total, "items": rows}

    def detail(self, event_id):
        _integer(event_id, 1, 2**63-1)
        with closing(self._connect()) as db:
            db.execute("BEGIN")
            row = db.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
            if not row:
                raise ValueError("unknown event")
            item = dict(row)
            observations.attach(db, [item])
            context_usage.attach(db, [item])
            choice_usage.attach(db, [item])
            guide = db.execute("""SELECT guide_hash FROM context_usage
                               WHERE event_id=? AND delivery_hash IS NULL""", (event_id,)).fetchone()
            return item, guide[0] if guide else None

    def stats(self, agent="", source="", days=7, skill="", traffic="", feedback=""):
        today = datetime.fromtimestamp(time.time()).date()
        where, params = _filters(days, today, agent, source, skill=skill)
        where = observations.condition(where, params, traffic, feedback)
        decisions, agents, skills = Counter(), Counter(), Counter()
        daily, daily_hits = Counter(), Counter()
        latencies, size, reads = [], 0, 0
        with closing(self._connect()) as db:
            db.execute("BEGIN")
            usage = context_usage.summaries(db, where, params)
            cooperation = choice_usage.summaries(db, where, params)
            sql = "SELECT ts,agent,decision,skill,elapsed_ms,bytes FROM events" + where
            for event in db.execute(sql, params):
                day = datetime.fromtimestamp(event["ts"]).date()
                daily[day] += 1
                agents[event["agent"]] += 1
                decisions[event["decision"]] += 1
                latencies.append(event["elapsed_ms"])
                size += event["bytes"]
                reads += int(event["bytes"] > 0)
                if event["decision"] in HITS:
                    daily_hits[day] += 1
                    if event["skill"]:
                        skills[event["skill"]] += 1
        first = today - timedelta(days=days - 1) if days else min(daily, default=today)
        end = today if days else max(today, max(daily, default=today))
        series = []
        while first <= end:
            series.append({"date": first.isoformat(), "total": daily[first], "hits": daily_hits[first]})
            first += timedelta(days=1)
        latencies.sort()
        total = len(latencies)
        usage["unmeasured"] = reads - usage["count"] - usage.pop("returned_with_source")
        return dict(total=total, hits=daily_hits.total(), bytes=size, reads=reads, usage=usage,
                    avg_ms=round(sum(latencies) / total, 3) if total else 0,
                    p50_ms=latencies[(total - 1)//2] if total else 0,
                    p95_ms=latencies[math.ceil(total * 0.95) - 1] if total else 0,
                    decisions=dict(decisions), daily=series, **({"cooperation":cooperation} if cooperation["requests"] else {}),
                    skills=_ranked(skills), agents=_ranked(agents))
