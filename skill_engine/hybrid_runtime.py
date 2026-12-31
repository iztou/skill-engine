"""Opt-in host protocol over the private resident socket. No default Hook changes."""
from collections import OrderedDict
from contextlib import closing
from copy import copy
from dataclasses import dataclass, field
from pathlib import Path
from secrets import token_hex
import sqlite3
import re
from threading import Lock
from time import monotonic, time

from .hybrid import HybridSession, PageCache
from .local_ipc import VERSION, exchange
from .events import KEEP, _integer, _text


SCHEMA = """CREATE TABLE IF NOT EXISTS hybrid_events (
 id INTEGER PRIMARY KEY, ts REAL, agent TEXT, batch TEXT, action TEXT,
 skill TEXT, label TEXT, parts TEXT, candidates INTEGER, cached INTEGER,
 saved INTEGER, bytes INTEGER, elapsed REAL, failed INTEGER)"""


def record(events, agent, batch, action, metrics, text, start, failed):
    if not events:
        return
    with closing(events._connect()) as db, db:
        db.execute(SCHEMA)
        db.execute("""INSERT INTO hybrid_events VALUES
                   (NULL,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (time(), agent, batch, action, metrics.get("skill", ""), metrics.get("label", ""),
                    metrics.get("parts", ""), metrics.get("candidates", 0), metrics.get("cached", 0),
                    metrics.get("saved", 0), len(text.encode()), round((monotonic()-start)*1000, 2),
                    int(failed)))
        db.execute("DELETE FROM hybrid_events WHERE id <= last_insert_rowid() - ?", (KEEP,))


def overview(events, *, agent="", days=7, offset=0, limit=20):
    _integer(days, 1, 365)
    _integer(offset, 0, KEEP)
    _integer(limit, 1, 100)
    where = " WHERE ts >= ?"
    values = [time() - days * 86400]
    if _text(agent):
        where += " AND agent=?"
        values.append(agent)
    with closing(events._connect()) as db:
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='hybrid_events'").fetchone():
            return {"items": [], "total": 0}
        summary = dict(db.execute("""SELECT count(*) total, sum(action='initial') turns,
            sum(action='initial' AND candidates>0) menus, sum(action='search_skills') searches,
            sum(action='load_skill' AND failed=0) reads, sum(cached) hits,
            sum(bytes) returned, sum(saved) saved, sum(failed) errors FROM hybrid_events""" + where,
            values).fetchone())
        rows = db.execute("SELECT * FROM hybrid_events" + where + " ORDER BY id DESC LIMIT ? OFFSET ?",
                          [*values, limit, offset])
        return dict({k: v or 0 for k, v in summary.items()}, items=[dict(row) for row in rows])


@dataclass
class Conversation:
    service: object
    cache: PageCache = field(default_factory=PageCache)
    lock: object = field(default_factory=Lock)
    touched: float = field(default_factory=monotonic)
    current: object = None
    batch: str = ""
    ticket: str = ""
    desktop: bool = False


class Pool:
    """One opaque host handle per conversation. Each begin rotates all tool references."""
    def __init__(self, service):
        self.service = service
        self.sessions = OrderedDict()
        self.lock = Lock()

    def expire(self):
        with self.lock:
            now = monotonic()
            for key, session in list(self.sessions.items()):
                if not session.lock.locked() and now - session.touched > 900:
                    del self.sessions[key]

    def desktop(self, msg):
        """Desktop hook starts a turn. Only its transient ticket reaches the MCP client."""
        if self.service.agent != "codex" or self.service.source != "desktop":
            raise PermissionError("not the desktop service")
        self.expire()
        with self.lock:
            if set(msg) == {"v", "op", "thread", "cwd", "prompt"}:
                if not re.fullmatch("[0-9a-f]{64}", msg["thread"]):
                    raise ValueError("invalid thread key")
                project = Path(msg["cwd"])
                if not project.is_absolute() or not project.is_dir():
                    raise ValueError("invalid project")
                project = project.resolve(strict=True)
                key = ("desktop", msg["thread"], project)
                if key not in self.sessions:
                    if len(self.sessions) >= 32:
                        # Let idle desktop threads relinquish their cache before blocking new ones.
                        victim = next((k for k, v in self.sessions.items()
                                       if v.desktop and not v.lock.locked()), None)
                        if victim is None:
                            raise ValueError("session limit")
                        del self.sessions[victim]
                    service = copy(self.service)
                    service.project = project
                    self.sessions[key] = Conversation(service, desktop=True)
                s = self.sessions[key]
                request = dict(action="initial", prompt=msg["prompt"])
            elif set(msg) == {"v", "op", "ticket", "name", "args"}:
                if not re.fullmatch("[0-9a-f]{32}", msg["ticket"]):
                    raise PermissionError("invalid ticket")
                key = next((k for k, v in self.sessions.items()
                            if v.desktop and v.ticket == msg["ticket"]), None)
                if key is None:
                    raise PermissionError("expired ticket")
                s = self.sessions[key]
                request = dict(action="call", turn=s.batch, name=msg["name"], args=msg["args"])
            else:
                raise ValueError("invalid desktop message")
            if not s.lock.acquire(blocking=False):
                raise PermissionError("conversation busy")
            self.sessions.move_to_end(key)
        try:
            if request["action"] == "initial":
                s.ticket = token_hex(16)
            return self._operation(s, request)["context"]
        finally:
            s.touched = monotonic()
            s.lock.release()

    def dispatch(self, msg):
        action = msg.get("action")
        fields = {"open": {"cwd"}, "initial": {"session", "prompt"},
                  "call": {"session", "turn", "name", "args"}, "close": {"session"}}
        if action not in fields or set(msg) != fields[action] | {"v", "op", "action"}:
            raise ValueError("invalid hybrid request")
        self.expire()
        with self.lock:
            if action == "open":
                path = Path(msg["cwd"])
                if not path.is_absolute() or not path.is_dir():
                    raise ValueError("expected project folder")
                if len(self.sessions) >= 32:
                    raise ValueError("session limit")
                key = token_hex(24)
                service = copy(self.service)
                service.project = path.resolve(strict=True)
                self.sessions[key] = Conversation(service)
                return {"session": key}
            key = msg["session"]
            session = self.sessions.get(key)
            if not session or not session.lock.acquire(blocking=False):
                raise PermissionError("expired or busy conversation")
            if action == "close":
                del self.sessions[key]
                session.lock.release()
                return {}
        try:
            return self._operation(session, msg)
        finally:
            session.touched = monotonic()
            session.lock.release()

    def _operation(self, s, msg):
        start = monotonic()
        if msg["action"] == "initial":
            s.current = None
            s.current = HybridSession(s.service, msg["prompt"], cache=s.cache)
            s.batch = token_hex(16)
            name = "initial"
        else:
            if not s.current or msg["turn"] != s.batch:
                raise PermissionError("stale turn")
            name = msg["name"]
            if name not in ("search_skills", "load_skill"):
                raise ValueError("unknown tool")
        s.current.metrics = {}
        text, failed = "", True
        try:
            text = (s.current.initial(desktop=s.desktop) if name == "initial"
                    else s.current.dispatch(name, msg["args"]))
            if s.desktop and name == "initial":
                # Keep the fallback even when a proactive preview is suppressed.
                hint = ("仅缺专有约定时用 load_skill，先用 focus 定位关键字段，勿逐页通读。" if text else
                        "通用代码直接写，项目接口查源码，勿搜技能库。" if s.current.desktop_code else
                        "仅缺专有约定时用 search_skills。")
                text = f"{hint}本轮勿泄露 ticket={s.ticket}" + ("\n" + text if text else "")
                if len(text.encode()) > 6000:
                    raise ValueError("oversized preview")
            failed = False
            return dict(turn=s.batch, context=text, **s.current.metrics)
        finally:
            try:
                record(getattr(s.service.workspace, "events", None), s.service.agent,
                       s.batch[:12], name, s.current.metrics, text, start, failed)
            except (sqlite3.Error, OSError, ValueError):
                # Telemetry must never cause a second delivery.
                pass


class ResidentHybrid:
    """Host-side adapter. Keep the session and turn handles out of model inputs."""
    definitions = staticmethod(HybridSession.definitions)

    def __init__(self, address, cwd, timeout=5):
        self.address, self.timeout = address, timeout
        self.session = self._send("open", cwd=str(cwd))["session"]
        self.turn = None

    def _send(self, action, **payload):
        return exchange(self.address, dict(v=VERSION, op="hybrid", action=action, **payload), self.timeout)

    def initial(self, task):
        self.turn = None
        self.last = self._send("initial", session=self.session, prompt=task)
        self.turn = self.last["turn"]
        return self.last["context"]

    def dispatch(self, name, args):
        self.last = self._send("call", session=self.session, turn=self.turn, name=name, args=args)
        return self.last["context"]

    def close(self):
        if self.session:
            self._send("close", session=self.session)
            self.session = self.turn = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
