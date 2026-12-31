"""Loopback-only private UI, with a separate token on each launch."""
from argparse import Namespace
from copy import copy
import hmac
from importlib.resources import files
from pathlib import Path
import secrets
import shlex
import sqlite3
import shutil
import sys
from threading import Lock, Timer
import time
import webbrowser

from . import __version__
from .connect import KNOWN, make_bundle
from .http_api import _Handler, _Server
from .manager import Manager
from .local_ipc import health, with_failures
from .shared_runtime import host_profile
from .policy import Policy, agent_id, MODES
from .retrieval import norm
from .service import Service
from .source_registry import Registry
from .source_editor import SourceEditor, SourceInvalid
from .source_updates import ACTIONS as UPDATE_ACTIONS
from .workspace import Conflict, Workspace
from . import audit, observations, insights

ALIASES = {agent_id(name): name for name in KNOWN}
WEB_ASSETS = {
    "text/javascript": ("locale.js", "app.js", "evaluation.js", "usage.js", "origins.js", "discovery.js", "updates.js",
                        "insights.js", "decisions.js", "governance.js", "composition.js"),
    "text/css": ("style.css", "review.css", "governance.css", "composition.css"),
    "image/svg+xml": ("mark.svg",),
}
ASSETS = {"/" + file: (file, mime) for mime, files in WEB_ASSETS.items() for file in files}
ASSETS["/"] = ("index.html", "text/html")


class Console:
    def __init__(self, args):
        from .governance.jobs import Jobs
        self.args = args
        self.governance_only = bool(getattr(args, "governance_snapshot", None) or
                                    getattr(args, "governance_only", False))
        if self.governance_only:
            # Do not build a Service, call doctor or register any agents in read-only mode.
            self.governance = Jobs(args)
            return
        self.work = Workspace(args.workspace)
        self.service = Service(args.home, hints=args.hints, model=args.model, cache=args.cache,
                               workspace=self.work, source="debug")
        self.service.call("doctor", {})
        self.governance = Jobs(args, self.service)
        self.editor = SourceEditor(self.service)
        for agent in ("generic", *KNOWN):
            self.work.register(agent)

    def clients(self):
        result = []
        for agent, row in self.work.agents().items():
            target = ALIASES.get(agent, agent)
            folder = self.work.root / row["bundle"]
            entries = []
            if (row["bundle"] and folder.parent == self.work.root and not folder.is_symlink()
                    and folder.is_dir()):
                for path in sorted(folder.iterdir()):
                    if path.is_file() and not path.is_symlink():
                        entries.append({"name": path.name, "path": str(path),
                                        "command": shlex.quote(str(path))})
            result.append(dict(id=agent, target=target, detected=bool(shutil.which(target)),
                               host=host_profile(agent,"desktop" if agent=="codex" else "hook"),
                               revision=row["revision"], enabled=row["enabled"], files=entries,
                               overrides=len(self.work.snapshot(agent)["rules"])))
        return result

    def skills(self, agent):
        snapshot = self.work.snapshot(agent)
        catalog = Manager(self.service.home)
        registry = Registry.read(self.work)
        policy = Policy(catalog, agent, registry=registry, project=self.service.project)
        catalog = policy.catalog
        policy.rules.update(snapshot["rules"])
        items = []
        for skill in catalog.skills:
            view = policy(skill)
            items.append(dict(id=skill.id, name=skill.name, description=skill.description,
                              origin=catalog.origin(skill, details=True),
                              tags=skill.tags, mode=view.mode, reason=view.reason, deployment=view.deployment,
                              rule=policy.rules.get(norm(skill.name), "inherit")))
        return dict(items=items, revision=snapshot["revision"], enabled=snapshot["enabled"],
                    registry_revision=registry.revision)

    def call(self, action, data):
        if action in ("governance_start", "governance_status"):
            return self.governance.call(action, data)
        if self.governance_only:
            if action == "init" and not data:
                return dict(governance_only=True, clients=[], hybrid=bool(self.args.model),
                            backend="governance", shared=False, workspace="")
            raise PermissionError("read-only console")
        if action in ("composition_status", "composition_preview", "composition_apply"):
            from .composition_sync import Compositions
            try:
                return Compositions(self.service.home, getattr(self.args, "composition_cli", None)).call(action, data)
            except Conflict:
                raise
            except ValueError as exc:
                raise SourceInvalid(str(exc)) from exc
        if action in UPDATE_ACTIONS or action in ("registry", "source_preview", "source_save", "discover", "trial", "import_preview", "import_save"):
            return self.editor.call(action, data)
        if action == "init":
            catalog = Policy(Manager(self.service.home), workspace=self.work, project=self.service.project).catalog
            root = self.work.root.parent
            desktop = None
            if self.work.root.name == ".console" and (root / "desktop_service.py").is_file():
                desktop = health(root) or with_failures({"offline": True},root)
            return dict(clients=self.clients(), count=len(catalog.skills), hybrid=bool(self.service.index),
                        desktop=desktop,
                        backend=getattr(catalog.manager,"backend","manager"),
                        shared=bool(desktop and not self.args.hints and self.args.home.expanduser().resolve()
                                    == (Path.home()/".skills-manager").resolve()),
                        workspace=str(self.work.root))
        if action == "evaluation":
            from .evaluation import page
            return page(self.work.events, **data)
        if action == "evaluate":
            from .evaluation import save
            if set(data) != {"initial", "batch", "expected", "passed"}:
                raise ValueError("invalid manual check")
            return save(self.work.events, **data)
        if action == "hybrid":
            from .hybrid_runtime import overview
            return overview(self.work.events, **data)
        if action == "insights":
            return insights.overview(self,data)
        if action == "simulate":
            return insights.simulate(self,data)
        if action == "audit":
            return audit.page(self.work,data)
        if action == "choice_feedback":
            from .choice_usage import feedback
            return feedback(self.work.events, data)
        if action in ("feedback","mark_traffic"):
            return observations.annotate(self,action,data)
        if action == "record":
            item, guide_hash = self.work.events.detail(data["id"])
            if guide_hash and item.get("usage"):
                from .sections import live_titles
                try:
                    item["usage"]["titles"] = live_titles(
                        item["skill"], guide_hash, item["usage"], home=self.service.home,
                        workspace=self.work.root, project=self.service.project)
                except (OSError, ValueError, RuntimeError, sqlite3.Error):
                    item["usage"]["titles"] = {}
            return item
        if action in ("stats", "records"):
            args = {k: data[k] for k in ("agent", "source", "days", "skill","traffic","feedback") if k in data}
            if action == "stats":
                return self.work.events.stats(**args)
            for key in ("decision", "loading", "label", "provider", "offset", "limit"):
                if key in data:
                    args[key] = data[key]
            return self.work.events.page(**args)
        if action == "add":
            return {"id": self.work.register(data["agent"])}
        agent = data["agent"]
        clients = self.work.agents()
        if agent not in clients:
            raise ValueError("unknown client")
        if action == "skills":
            return self.skills(agent)
        if action == "debug":
            service = copy(self.service)
            service.agent = agent
            if data.get("lexical"):
                service.index = None
            start = time.perf_counter()
            params = dict(query=data["query"], limit=5, read=data.get("read", False))
            if "capabilities" in data:
                params["capabilities"] = data["capabilities"]
            result = service.call("route", params)
            result["elapsed_ms"] = round((time.perf_counter() - start)*1000, 2)
            from .explanation import explain
            result["explanation"] = explain(service,params,result)
            return result
        revision = data["revision"]
        if revision != clients[agent]["revision"]:
            raise Conflict("stale")
        if action == "rules":
            changes = data["changes"]
            if not isinstance(changes, dict) or not changes:
                raise ValueError("empty changes")
            current = self.skills(agent)
            valid = {s["name"] for s in current["items"]}
            if not all(name in valid and mode in MODES | {"inherit"} for name, mode in changes.items()):
                raise ValueError("invalid rule")
            self.work.change(agent, revision, changes=changes)
            return self.skills(agent)
        if action == "toggle":
            if type(data["enabled"]) is not bool:
                raise ValueError("expected boolean")
            self.work.change(agent, revision, enabled=data["enabled"])
        elif action == "stage":
            target = ALIASES.get(agent, agent)
            folder = self.work.root / (target + "-" + secrets.token_hex(5))
            mode = data.get("mode", "summary")
            if set(data)-{"agent","revision","mode","shared"} or type(data.get("shared",False)) is not bool:
                raise ValueError("invalid stage parameters")
            if data.get("shared") and not self.call("init",{})["shared"]:
                raise ValueError("shared service is not available for this workspace")
            if mode not in ("guide", "summary","segmented"):
                raise ValueError("invalid mode")
            args = Namespace(targets=[target], out=folder, agent=None, policy=None, hints=self.args.hints,
                             home=self.args.home, mode="guide" if mode=="segmented" else mode, allow=[], budget=6000,
                             segmented=mode=="segmented",shared_root=self.work.root.parent if data.get("shared") else None,
                             workspace=self.work.root, model=self.args.model, cache=self.args.cache)
            make_bundle(args)
            self.work.change(agent, revision, bundle=folder.name)
        else:
            raise ValueError("unknown action")
        return {"clients": self.clients()}


class Handler(_Handler):
    def _dispatch(self):
        if self.headers.get_all("Host", []) != [self.server.host]:
            return self._fail(403, "host")
        if self.command == "GET" and self.path in ASSETS:
            name, mime = ASSETS[self.path]
            raw = files("skill_engine").joinpath("web", name).read_bytes()
            if name == "index.html":
                raw = raw.replace(b"{{VERSION}}", __version__.encode("ascii"))
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Content-Type", mime+"; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(raw)
            return
        if self.command != "POST" or not self.path.startswith("/api/"):
            return self._fail(404, "not_found")
        if (self.headers.get_all("Origin", []) not in ([], ["http://" + self.server.host])
                or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
                or "Transfer-Encoding" in self.headers):
            return self._fail(403, "origin")
        if not hmac.compare_digest(self.headers.get("Authorization", "").encode(), self.server.secret):
            return self._fail(401, "unauthorized")
        data = self._body()
        if data is None:
            return
        try:
            with self.server.guard:
                response = self.server.console.call(self.path[5:], data)
        except Conflict:
            return self._fail(409, "conflict")
        except SourceInvalid as exc:
            return self._reply(400, {"error": "source_invalid", "message": str(exc)})
        except (ValueError, KeyError, TypeError):
            return self._fail(400, "invalid_request")
        except PermissionError:
            return self._fail(403, "permission")
        except Exception:
            return self._fail(500, "service_error")
        self._reply(200, response)

    do_GET = do_POST = _dispatch


def create_server(args):
    console = Console(args)
    token = secrets.token_urlsafe(32)
    if not 0 <= args.port <= 65535:
        raise ValueError("invalid port")
    server = _Server(("127.0.0.1", args.port), Handler)
    server.guard = Lock()
    server.host = "127.0.0.1:" + str(server.server_port)
    server.secret = ("Bearer " + token).encode()
    server.console = console
    return server, "http://" + server.host + "/#" + token


def serve(args):
    with_server, url = create_server(args)
    with with_server as server:
        print("Skill Engine console " + url, file=sys.stderr, flush=True)
        if args.open:
            Timer(0.25, webbrowser.open, args=(url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
