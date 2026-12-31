"""Optional shared local Hook transport and read-only Agent-scoped continuations."""

from pathlib import Path
import sys

from .policy import agent_id


def add_flags(hook, connect, route, section):
    for parser in (hook, connect, route):
        parser.add_argument(
            "--segmented",
            action="store_true",
            help="return bounded context with a pinned continuation for long guides",
        )
    for parser in (hook, connect):
        parser.add_argument(
            "--capability",
            action="append",
            help="report a runtime capability (repeatable, overrides detection)",
        )
        parser.add_argument(
            "--shared-root",
            type=Path,
            help="use the local resident of this checkout with the same home and workspace",
        )
    section.add_argument("--agent")
    section.add_argument("--home", type=Path)
    section.add_argument("--workspace", type=Path)
    section.add_argument("--policy", type=Path)
    section.add_argument("--capability", action="append")


def host_profile(agent, source):
    """Transport support only. A staged adapter is not proof of a live installation."""
    agent = agent_id(agent)
    desktop = source == "desktop" and agent == "codex"
    hook = source == "hook"
    return dict(
        auto_trigger=desktop or hook and agent in {"pi", "kimi", "claude_code", "codex"},
        inject=desktop or source in {"hook", "proxy"},
        section=desktop or source in {"hook", "mcp", "http", "cli"},
        receipts=desktop,
    )


def run_section(args):
    from .sections import read_section
    from .service import Service
    from .workspace import WorkspaceView

    if args.reference.startswith("s1-"):
        view = WorkspaceView(args.workspace) if args.workspace else None
        service = Service(
            args.home or Path.home() / ".skills-manager",
            args.agent or "generic",
            policy=args.policy,
            workspace=view,
        )
        params = dict(reference=args.reference, part=args.part)
        if args.capability is not None:
            params["capabilities"] = args.capability
        content = service.call("section", params)["content"]
    else:
        # Existing desktop references cannot be rebound with a new caller, policy or workspace.
        if any((args.agent, args.home, args.workspace, args.policy, args.capability)):
            raise ValueError("desktop references do not accept scope overrides")
        content = read_section(
            args.reference,
            args.part,
            home=Path.home() / ".skills-manager",
            workspace=Path(__file__).resolve().parents[1] / ".console",
            project=Path.cwd().resolve(),
        )
    sys.stdout.write(content)


def prepare_hook(service, message):
    """Validate the local adapter contract before sharing the resident's index."""
    from copy import copy
    from .hooks import Context

    extra = {"cooperative","proof","reader"}
    if set(message).intersection(extra):
        if (not extra.issubset(message) or message["cooperative"] is not True or
                not isinstance(message["proof"],str) or not isinstance(message["reader"],str)):
            raise ValueError("invalid choice handshake")
    if set(message)-extra != {
        "v",
        "op",
        "agent",
        "home",
        "workspace",
        "cwd",
        "prompt",
        "mode",
        "budget",
        "allow",
        "segmented",
        "capabilities",
    }:
        raise ValueError("invalid Hook fields")
    agent = message["agent"]
    workspace = service.workspace
    if (
        not workspace
        or message["home"] != str(service.home.expanduser().resolve())
        or message["workspace"] != str(workspace.root.resolve())
        or service.policy
        or service.hints
    ):
        raise PermissionError("Hook and resident scope must match")
    if not isinstance(agent, str) or agent != agent_id(agent) or agent not in workspace.agents():
        raise PermissionError("unregistered Hook agent")
    project, allow = message["cwd"], message["allow"]
    if (
        not isinstance(project, str)
        or not Path(project).is_absolute()
        or not Path(project).is_dir()
        or not isinstance(allow, list)
        or not all(isinstance(v, str) and v for v in allow)
        or type(message["segmented"]) is not bool
        or type(message["budget"]) is not int
    ):
        raise ValueError("invalid Hook options")
    # Never mutate the resident's Codex identity or retain another client's hints.
    view = copy(service)
    view.agent, view.source, view.project = agent, "hook", Path(project).resolve(strict=True)
    return Context(
        view, message["budget"], message["mode"], tuple(allow), message["segmented"], message["capabilities"],
        message.get("cooperative", False), message.get("proof",""), message.get("reader","skill_choose")
    )


def run_shared_hook(args, identity, workspace):
    """One request, with a cold fallback only if nothing has been sent."""
    from .hooks import Context, MARK, read_hook
    from .local_ipc import Offline, VERSION, endpoint, exchange, report_failure
    from .service import Service

    if args.policy or args.hints:
        raise ValueError("shared Hook uses the resident workspace, omit --policy and --hints")
    import os
    import shlex
    cooperative = getattr(args,"cooperative",False)
    proof = os.environ.get("SKILL_ENGINE_READER_PROOF","") if cooperative else ""
    path = getattr(args,"reader",None)
    reader = shlex.quote(str(path.resolve())) if path else "skill_choose"
    if path and not (path.is_file() and os.access(path,os.X_OK)):
        proof = ""
    profile = Context(None, args.budget, args.mode, tuple(args.allow), args.segmented, args.capability,
                      cooperative,proof,reader)
    agent = agent_id(identity)
    root = args.shared_root.expanduser().resolve()

    class Adapter:
        cooperative = profile.cooperative

        def safe_lookup(self, text):
            if not text.strip() or MARK in text or len(text) > 8192:
                return dict(decision="none", reason="skip_input", context="")
            try:
                try:
                    message = dict(
                        v=VERSION,
                        op="hook",
                        prompt=text,
                        agent=agent,
                        cwd=str(Path.cwd().resolve()),
                        workspace=str(workspace.root.resolve()),
                        home=str(args.home.expanduser().resolve()),
                        mode=profile.mode,
                        budget=profile.budget,
                        allow=list(profile.allow),
                        segmented=profile.segmented,
                        capabilities=profile.capabilities,
                    )
                    if profile.cooperative:
                        message.update(cooperative=True,proof=profile.proof,reader=profile.reader)
                    result = exchange(endpoint(root), message)
                    if (
                        not isinstance(result, dict)
                        or not isinstance(result.get("context"), str)
                        or len(result["context"].encode()) > profile.budget
                    ):
                        raise ValueError("invalid resident response")
                    return result
                except Offline:
                    report_failure(root, agent, "offline")
                    service = Service(
                        args.home,
                        agent,
                        model=args.model,
                        cache=args.cache,
                        workspace=workspace,
                        source="hook",
                    )
                    from dataclasses import replace

                    return replace(profile, service=service).lookup(text)
            except Exception as exc:
                report_failure(root, agent, "timeout" if isinstance(exc, TimeoutError) else "error")
                print("Skill Engine: shared lookup failed, omitted context", file=sys.stderr)
                return dict(decision="none", reason="lookup_error", context="")

    read_hook(Adapter(), args.format)
