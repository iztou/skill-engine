"""Local, single-model server for Codex Desktop and opt-in Agent adapters."""
from collections import deque
from contextlib import contextmanager
import fcntl
import math
import os
import socketserver
import stat
import threading
import time

from .desktop import desktop_service, route_text
from .local_ipc import VERSION, check_directory, encode, endpoint, receive
from .manager import Manager
from .policy import Policy


class Runtime:
    def __init__(self, service):
        from .hybrid_runtime import Pool
        self.hybrid_sessions = Pool(service)
        self.service = service
        self.lock = threading.Lock()
        self.started = time.monotonic()
        self.requests = self.contexts = self.injected = self.errors = 0
        self.agents = {}

    def _observe(self, agent, start, context=False, *, desktop=False, error=False):
        elapsed = round((time.perf_counter() - start)*1000, 3)
        with self.lock:
            row = self.agents.setdefault(agent, dict(requests=0, contexts=0, errors=0,
                                                      samples=deque(maxlen=1024)))
            row["samples"].append(elapsed)
            if error:
                self.errors += 1
                row["errors"] += 1
            else:
                self.requests += 1
                self.contexts += int(bool(context))
                # Legacy status counts desktop outputs only. Receipts, not
                # this operational counter, determine confirmed delivery.
                self.injected += int(desktop and bool(context))
                row["requests"] += 1
                row["contexts"] += int(bool(context))

    def status(self):
        # The model lock can be busy. Counter reads do not require waiting
        # for a long encoding job or exposing any embedding cache keys.
        index = self.service.index
        hybrid = isinstance(getattr(index, "vectors", None), dict)
        cache = dict(entries=0, hits=0, misses=0, page_entries=0, page_hits=0, page_misses=0)
        if hybrid:
            cache.update(entries=len(index.vectors), hits=index.hits, misses=index.misses,
                         page_entries=len(index.page_vectors), page_hits=getattr(index, "page_hits", 0),
                         page_misses=getattr(index, "page_misses", 0))
        agents = {}
        with self.lock:
            for agent, row in self.agents.items():
                samples = sorted(row["samples"])
                agents[agent] = dict(requests=row["requests"], contexts=row["contexts"], errors=row["errors"],
                                     p50_ms=samples[(len(samples)-1)//2],
                                     p95_ms=samples[math.ceil(len(samples)*.95)-1],
                                     fail_open=0, timeouts=0, fallbacks=0)
            return dict(pid=os.getpid(), uptime_s=int(time.monotonic()-self.started),
                        requests=self.requests, contexts=self.contexts, injected=self.injected, errors=self.errors,
                        model="hybrid" if hybrid else "lexical", cache=cache, agents=agents)

    def dispatch(self, message):
        if not isinstance(message, dict) or message.get("v") != VERSION:
            raise ValueError("protocol version")
        if message == {"v": VERSION, "op": "status"}:
            return self.status()
        if message.get("op") == "hybrid":
            return self.hybrid_sessions.dispatch(message)
        if message.get("op") == "desktop_hybrid":
            start = time.perf_counter()
            try:
                result = self.hybrid_sessions.desktop(message)
            except Exception:
                self._observe("codex", start, error=True)
                raise
            self._observe("codex", start, result)
            return result
        prompt = message.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 8192:
            raise ValueError("invalid prompt")
        start = time.perf_counter()
        if message.get("op") == "hook":
            from .shared_runtime import prepare_hook
            context = prepare_hook(self.service, message)
            agent = context.service.agent
        elif message.get("op") == "route" and set(message) - {"cwd", "delivery"} == {"v", "op", "prompt"}:
            context, agent = None, "codex"
        else:
            raise ValueError("invalid request")
        # Service uses fresh read-only catalog + policy snapshots per request.
        # SemanticIndex already serializes access to its model and vector cache.
        try:
            if context:
                result = context.lookup(prompt)
                text = result["context"]
            else:
                response = route_text(self.service, prompt, message.get("cwd"), delivery=message.get("delivery"))
                text = response["hookSpecificOutput"]["additionalContext"] if response else None
                result = text
        except Exception:
            self._observe(agent, start, error=True)
            raise
        self._observe(agent, start, text, desktop=context is None)
        return result


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            result = self.server.runtime.dispatch(receive(self.request, 1.0))
            reply = encode({"ok": True, "v": VERSION, "data": result})
        except Exception:
            reply = encode({"ok": False, "v": VERSION})
        try:
            self.request.settimeout(1)
            self.request.sendall(reply)
        except OSError:
            pass


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    request_queue_size = 16

    def __init__(self, path, runtime):
        self.runtime = runtime
        self.slots = threading.BoundedSemaphore(8)
        super().__init__(str(path), Handler)

    def service_actions(self):
        if isinstance(self.runtime, Runtime):
            self.runtime.hybrid_sessions.expire()

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


@contextmanager
def bound_server(address, runtime):
    check_directory(address.parent, create=True)
    lock = address.with_suffix(".lock")
    with os.fdopen(os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+b") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if os.path.lexists(address):
            info = address.lstat()
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
                raise PermissionError("unexpected object at socket path")
            address.unlink()
        with Server(address, runtime) as server:
            try:
                address.chmod(0o600)
                yield server
            finally:
                address.unlink(missing_ok=True)


def run(root):
    os.umask(0o077)
    service = desktop_service(root)
    # An upgraded installation may start the resident before its first console session.
    from .source_updates import baseline
    baseline(service)
    # Load the model and restore metadata vectors before declaring readiness.
    # This does not route a user prompt or write a console record.
    catalog = Policy(Manager(service.home), "codex", workspace=service.workspace).catalog
    skills = [s for s in catalog.skills if s.name != "skill-discovery"]
    service.index.similarities(skills, "warmup")
    with bound_server(endpoint(root), Runtime(service)) as server:
        server.serve_forever(poll_interval=0.25)
