"""Copy into a Python 3.11+ host. A turn owns its reader callbacks and byte budget."""
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from http.client import HTTPConnection, HTTPException
import json
import os
import re
from threading import Lock
from typing import NamedTuple

INITIAL, FOLLOWUP = 6000, 12000
PART = re.compile(r"start|index|(?:index:)?[1-9][0-9]{0,5}")
REF = re.compile(r"c2-[0-9a-f]{48}")


def _size(text):
    try:
        return len(text.encode()) if isinstance(text, str) else 0
    except UnicodeEncodeError:
        return 0


def _context(reply, limit=INITIAL):
    text = reply.get("context")
    size = reply.get("bytes")
    if (isinstance(text, str) and text.startswith("<skill-engine-context ")
            and text.endswith("</skill-engine-context>") and type(size) is int
            and 0 < size <= min(limit, INITIAL) and _size(text) == size
            and not re.search(r"[pq]2-[0-9a-f]{48}", text)):
        return text
    return ""


@dataclass(frozen=True)
class Agent:
    port: int
    agent: str
    timeout: float = 2.0
    token: str = field(default_factory=lambda: os.getenv("SKILL_ENGINE_TOKEN", ""), repr=False)

    def __post_init__(self):
        if not 1 <= self.port <= 65535 or not re.fullmatch("[a-z][a-z0-9_.-]{0,47}", self.agent):
            raise ValueError("expected a local port and canonical agent ID")

    def _request(self, action, **params):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        try:
            with closing(HTTPConnection("127.0.0.1", self.port, timeout=self.timeout)) as conn:
                if action == "health":
                    conn.request("GET", "/health", headers=headers)
                else:
                    body = json.dumps(params, ensure_ascii=False).encode()
                    conn.request("POST", "/v2/" + action, body, headers)
                with conn.getresponse() as response:
                    if response.status != 200 or response.headers.get_content_type() != "application/json":
                        return {}
                    data = response.read(65537)
                    if len(data) > 65536:
                        return {}
                    reply = json.loads(data.decode())
                    if (isinstance(reply, dict) and type(reply.get("schema")) is int and reply["schema"] == 2
                            and reply.get("agent", self.agent) == self.agent):
                        return reply
        except (OSError, HTTPException, ValueError, RecursionError):
            pass
        return {}

    def alive(self):
        """A health response proves neither agent identity nor tool availability."""
        return self._request("health").get("status") == "ok"

    @contextmanager
    def turn(self, message, trial=None):
        """Register tools via trial(choose, decline, sample). Only the current user turn is sent."""
        query = message.get("content") if isinstance(message, dict) else None
        if (not isinstance(query, str) or len(query) > 8192 or message.get("role") != "user"
                or message.get("type", "message") != "message" or not query.strip()
                or "\0" in query or "<skill-engine-context " in query or not _size(query)):
            yield ""
            return
        reader = _Reader(self._request)
        try:
            params = reader.test(trial) if callable(trial) else {}
            reply = self._request("offer", query=query, **params)
            yield reader.bind(reply, bool(params)) if reply.get("agent") == self.agent else ""
        finally:
            with reader.lock:
                reader.refs.clear()


class _Choice(NamedTuple):
    task: str
    skill: str
    label: str
    pending: bool


class _Reader:
    def __init__(self, request):
        self.request = request
        self.lock = Lock()
        self.remaining = FOLLOWUP
        self.refs = {}
        self.sample = self.proof = ""

    def test(self, trial):
        probe = self.request("probe")
        sample = probe.get("reference")
        if (probe.get("status") != "probe" or probe.get("part") != "start"
                or not isinstance(sample, str) or not re.fullmatch("p2-[0-9a-f]{48}", sample)):
            return {}
        self.sample = sample
        try:
            # Ask the host to traverse its actual tool dispatcher. It never sees the proof.
            if trial(self.choose, self.decline, sample) is True and self.proof:
                return {"proof": self.proof}
        except Exception:
            pass  # Tool registration or dispatch failed. Continue without a reader.
        finally:
            self.sample = self.proof = ""
        return {}

    def bind(self, reply, ready):
        text, groups = _context(reply), reply.get("groups")
        if not text or not isinstance(groups, list) or not 1 <= len(groups) <= 4:
            return ""
        refs = {}
        for n, group in enumerate(groups, 1):
            if not isinstance(group, dict) or group.get("id") != f"t{n}":
                return ""
            candidates = group.get("candidates")
            if not isinstance(candidates, list) or len(candidates) > 2:
                return ""
            for item in candidates:
                if not isinstance(item, dict):
                    return ""
                ref = item.get("reference")
                if not ref:
                    continue
                if (not ready or not isinstance(ref, str) or not REF.fullmatch(ref) or ref in refs
                        or group.get("decision") not in ("select", "ambiguous")
                        or item.get("mode") != "on_demand" or not _size(item.get("skill"))):
                    return ""
                refs[ref] = _Choice(group["id"], item["skill"], item.get("label"), group["decision"] == "ambiguous")
        if any(ref not in refs for ref in REF.findall(text)):
            return ""
        self.refs = refs
        return text

    def _retire(self, task):
        self.refs = {ref: entry for ref, entry in self.refs.items() if entry.task != task}

    def decline(self, reference: str) -> bool:
        with self.lock:
            entry = self.refs.get(reference) if isinstance(reference, str) else None
            if not entry or not entry.pending:
                return False
            self._retire(entry.task)
            return self.request("decline", reference=reference).get("status") == "declined"

    def choose(self, reference: str, part: str = "start") -> str:
        if not isinstance(reference, str) or not isinstance(part, str) or not PART.fullmatch(part):
            return ""
        with self.lock:
            if self.sample and reference == self.sample and part == "start":
                self.sample = ""
                reply = self.request("choose", reference=reference, part=part)
                proof = reply.get("proof")
                if (reply.get("status") == "ready" and isinstance(proof, str)
                        and re.fullmatch("q2-[0-9a-f]{48}", proof)):
                    self.proof = proof
                    return "ready"
                return ""
            entry = self.refs.get(reference)
            if not entry or not self.remaining or (entry.pending and part != "start"):
                return ""
            reply = self.request("choose", reference=reference, part=part)
            text = _context(reply, self.remaining)
            if (not text or reply.get("status") not in ("returned", "index_only")
                    or reply.get("task") != entry.task or reply.get("skill") != entry.skill
                    or reply.get("label") != entry.label or any(r != reference for r in REF.findall(text))):
                return ""
            self._retire(entry.task)
            self.refs[reference] = entry._replace(pending=False)
            self.remaining -= _size(text)
            return text
