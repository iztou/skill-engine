"""Local discovery, routing, continuations and opt-in workspace administration."""
import argparse
import json
import os
import shlex
from pathlib import Path
import sqlite3
import sys

from . import __version__
from .service import Service


def parser(*, default_home=None):
    root = argparse.ArgumentParser(prog="skill-engine", description=__doc__)
    root.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--home", type=Path, default=default_home or Path.home() / ".skills-manager",
                        help="Skills Manager directory or a standalone Skill Engine installation")
    common.add_argument("--workspace", type=Path, help="select a workspace and its route log (standalone default: configured workspace)")
    common.add_argument("--agent", help="caller ID, default generic")
    common.add_argument("--policy", type=Path, help="explicit TOML policy file")
    common.add_argument("--model", type=Path, help="verified local multilingual MiniLM directory")
    common.add_argument("--cache", type=Path, help="optional local metadata vector cache directory")
    common.add_argument("--hints", type=Path, help="additional local intent phrases (JSON)")
    commands = root.add_subparsers(dest="command", required=True)
    from . import lifecycle
    lifecycle.register(commands)
    console = commands.add_parser("console", parents=[common], help="start private loopback management UI")
    console.add_argument("--checkout-workspace", type=Path, help=argparse.SUPPRESS)
    console.add_argument("--port", type=int, default=0)
    console.add_argument("--open", action="store_true", help="open default browser")
    console.add_argument("--governance-snapshot", type=Path, help="open a backup in an isolated read-only console")
    console.add_argument("--governance-only", action="store_true", help="serve only the read-only governance view")
    console.add_argument("--governance-evidence-home", type=Path, help="explicit install records for governance")
    compose = commands.add_parser("composition", help="preview or confirm the Ponytail composition")
    compose.add_argument("step", choices=("status", "preview", "apply"))
    compose.add_argument("op", choices=("create", "sync", "restore", "recover"), nargs="?")
    compose.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    compose.add_argument("--confirm", help="exact token from the matching preview")
    for p in (compose, console):
        p.add_argument("--composition-cli", type=Path,
                       help="absolute path of trusted Skills Manager CLI, required for confirmed changes")
    audit = commands.add_parser("governance", help="read-only library, upstream and redundancy analysis")
    source = audit.add_mutually_exclusive_group()
    source.add_argument("--home", type=Path, help="live Skills Manager or standalone home")
    source.add_argument("--snapshot", type=Path, help="isolated backup containing skills-manager.db and skills/")
    audit.add_argument("--evidence-home", type=Path, help="profile containing install locks, plugin metadata and AGENTS.md")
    audit.add_argument("--lock", type=Path, action="append", default=[], help="extra installation lock file")
    audit.add_argument("--instructions", type=Path, action="append", default=[], help="additional AGENTS.md to respect")
    audit.add_argument("--workspace", type=Path, help="read existing live event statistics only")
    audit.add_argument("--project", type=Path, help="include live project roots and instructions")
    audit.add_argument("--model", type=Path, help="verified local MiniLM, without a disk cache")
    audit.add_argument("--repo", action="append", default=[], metavar="OWNER/REPO=DIR", help="read an existing Git clone")
    audit.add_argument("--online", action="store_true", help="allow read-only GitHub checks on candidate repositories")
    audit.add_argument("--search-github", action="store_true",
                       help="with --online, also send up to five unresolved import names to GitHub search")
    audit.add_argument("--preferences", type=Path, help="exported keep/ignore decisions")
    commands.add_parser("doctor", parents=[common], help="check catalog and effective policy")
    sources = commands.add_parser("sources", parents=[common], help="inspect local source provenance")
    sources.add_argument("name", nargs="?", help="optional exact skill name or ID")
    for action in ("route", "search"):
        p = commands.add_parser(action, parents=[common],
                                help="decide on one skill" if action == "route" else "rank metadata only")
        p.add_argument("query", help="name, ID, task text or - for stdin")
        p.add_argument("--limit", type=int, choices=range(1, 21), default=3, metavar="1..20")
        if action == "route":
            route = p
            p.add_argument("--capability", action="append", help="report an available runtime capability (repeatable)")
            p.add_argument("--read", action="store_true", help="include selected on-demand Markdown")
    p = commands.add_parser("load", parents=[common], help="read an exact name or ID")
    p.add_argument("name")
    p.add_argument("--query", help="original task for a dynamic source")
    p.add_argument("--implementation-id", help="expected implementation ID returned by route")
    p.add_argument("--capability", action="append", help="report an available runtime capability (repeatable)")
    p.add_argument("--file", default="SKILL.md")
    p.add_argument("--lines", help="inclusive line range, e.g. 1:12")
    section = commands.add_parser("section", help="read one part of a version-pinned guide")
    section.add_argument("reference", help="opaque identifier from the current guide")
    section.add_argument("part", help="one part number, index or index:N")
    mcp = commands.add_parser("mcp", parents=[common], help="run an MCP stdio server")
    http = commands.add_parser("http", parents=[common], help="run the loopback HTTP API")
    http.add_argument("--port", type=int, default=0, help="default: select an available port")
    from .hooks import FORMATS
    inject = argparse.ArgumentParser(parents=[common], add_help=False)
    inject.add_argument("--allow", action="append", default=[], help="allow only this skill (repeatable)")
    inject.add_argument("--mode", choices=["guide", "summary"], default=None)
    inject.add_argument("--budget", type=int, default=6000, help="context byte cap, 512..32768")
    hook = commands.add_parser("hook", parents=[inject], help="route one stdin event")
    hook.add_argument("--format", choices=FORMATS, default="generic")
    connect = commands.add_parser("connect", parents=[inject], help="detect clients and stage isolated adapters")
    connect.add_argument("targets", nargs="*", help="client names, default: installed clients")
    connect.add_argument("--out", type=Path, help="create new bundle directory, default preview")
    from . import shared_runtime
    shared_runtime.add_flags(hook, connect, route, section)
    proxy = commands.add_parser("proxy", parents=[inject], help="loopback model gateway")

    proxy.add_argument("--upstream", required=True, help="fixed provider base URL")
    proxy.add_argument("--port", type=int, default=0)
    proxy.add_argument("--timeout", type=float, default=60)
    for p in (hook, connect, proxy, http, mcp):
        p.add_argument("--cooperative", action="store_true", help="opt into bounded v2 routing")
    hook.add_argument("--reader", type=Path, help="host-owned bounded selection command")
    for p in (http, mcp):
        p.add_argument("--chooser-only", action="store_true", help="accept only v2 choose and decline")
    for action in ("probe","offer","choose","decline"):
        p = commands.add_parser(action, parents=[common], help="v2 " + action)
        if action == "offer":
            p.add_argument("query", help="request or - for stdin")
            p.add_argument("--proof", help="scoped proof from a completed reader probe")
            p.add_argument("--mode", choices=("summary","guide"), default="guide")
            p.add_argument("--budget", type=int, default=6000)
        elif action in ("choose","decline"):
            p.add_argument("reference")
            if action == "choose":
                p.add_argument("part", nargs="?", default="start")
                p.add_argument("--reader", type=Path, help=argparse.SUPPRESS)
        if action != "offer":
            p.add_argument("--hook-reader", action="store_true", help=argparse.SUPPRESS)
        p.add_argument("--allow",action="append",default=[])
        p.add_argument("--capability",action="append")
    admin = commands.add_parser("choices", help="revoke active choices or re-enable negotiation")
    admin.add_argument("state",choices=("enable","disable"))
    admin.add_argument("--workspace",type=Path,required=True)
    return root


def execute(args, *, installed_home=None):
    from .lifecycle import installed_scope

    installed_scope(args, installed_home)
    if args.command == "composition":
        from .composition_sync import Compositions
        params = {k: getattr(args, k) for k in ("op",) if getattr(args, k) is not None}
        if args.confirm is not None:
            params["token"] = args.confirm
        return Compositions(args.home, args.composition_cli).call("composition_" + args.step, params)
    if args.command == "governance":
        from .governance.analysis import command
        return command(args)
    if getattr(args, "lifecycle", False):
        from . import lifecycle
        return lifecycle.run(args)
    if args.command == "section":
        from .shared_runtime import run_section
        return run_section(args)
    if args.command == "choices":
        from .cooperation import set_enabled
        from .workspace import WorkspaceView
        view = WorkspaceView(args.workspace)
        set_enabled(view, args.state=="enable")
        return {"schema":2,"enabled":args.state=="enable"}
    if getattr(args, "chooser_only", False) and not args.cooperative:
        raise ValueError("--chooser-only requires --cooperative")
    if hasattr(args, "mode") and not args.mode:
        args.mode = "summary" if args.command == "proxy" else "guide"
    if args.command == "connect":
        from .connect import make_bundle
        return make_bundle(args)
    native = getattr(args, "format", "")
    identity = args.agent or (native if native in {"codex", "kimi", "claude"} else "generic")
    if args.command == "console":
        from .console import serve
        if args.policy or args.agent:
            raise ValueError("the console manages its own per-agent policies")
        if not args.governance_snapshot and not args.governance_only:
            args.workspace = args.workspace or args.checkout_workspace or Path.cwd() / ".console"
        return serve(args)
    workspace = None
    if args.command == "hook" and args.shared_root and args.workspace is None:
        args.workspace = args.shared_root.resolve() / ".console"
    if args.workspace:
        from .workspace import Workspace
        workspace = Workspace(args.workspace)
        workspace.register(identity)
    source = args.command if args.command in ("hook", "proxy", "http", "mcp") else "cli"
    if getattr(args,"hook_reader",False):
        source = "hook"
    if args.command == "hook" and args.shared_root:
        from .shared_runtime import run_shared_hook
        return run_shared_hook(args, identity, workspace)
    service = Service(args.home, identity, args.policy, args.hints, args.model, args.cache,
                      workspace=workspace, source=source)
    if args.command in ("probe", "offer", "choose", "decline"):
        from .negotiation import Gateway
        path = getattr(args,"reader",None)
        gateway = Gateway(service,allow=args.allow,capabilities=args.capability,
                          mode=getattr(args,"mode","guide"),budget=getattr(args,"budget",6000),
                          reader=shlex.quote(str(path.resolve())) if path else "engine choose")
        params = {}
        if args.command == "offer":
            params.update(query=sys.stdin.read(8193) if args.query=="-" else args.query)
            proof = args.proof if args.proof is not None else os.environ.get("SKILL_ENGINE_READER_PROOF")
            if proof is not None:
                params["proof"] = proof
        elif args.command != "probe":
            params["reference"] = args.reference
            if args.command == "choose":
                params["part"] = args.part
        return gateway.call(args.command,params)
    if args.command in ("hook", "proxy"):
        from .hooks import Context, read_hook
        proof = os.environ.get("SKILL_ENGINE_READER_PROOF","") if args.command=="hook" and args.cooperative else ""
        path = getattr(args, "reader", None)
        reader = shlex.quote(str(path.resolve())) if path else "skill_choose"
        if path and not (path.is_file() and os.access(path, os.X_OK)):
            proof = ""
        context = Context(service, args.budget, args.mode, tuple(args.allow),
                          segmented=getattr(args, "segmented", False), capabilities=getattr(args, "capability", None),
                          cooperative=args.cooperative, proof=proof, reader=reader)
        if args.command == "hook":
            read_hook(context, args.format)
        else:
            from .proxy import serve
            service.call("doctor", {})
            serve(context.transform, args.upstream, args.port, args.timeout)
        return None
    if args.command in ("http", "mcp"):
        service.call("doctor", {})
        options = {}
        if args.cooperative:
            from .negotiation import Gateway
            if not workspace:
                raise ValueError("v2 servers require --workspace")
            options["gateway"] = Gateway(service,chooser_only=args.chooser_only)
        if args.command == "mcp":
            from .mcp_server import serve
            serve(service, **options)
        else:
            from .http_api import serve
            serve(service, args.port, **options)
        return None
    params = {}
    if args.command == "sources" and args.name:
        params["name"] = args.name
    elif args.command == "load":
        params = dict(name=args.name, file=args.file, lines=args.lines)
    elif args.command in ("route", "search"):
        query = sys.stdin.read(8193) if args.query == "-" else args.query
        params = dict(query=query, limit=args.limit)
        if args.command == "route":
            params["read"] = args.read or args.segmented
            if args.segmented:
                params["segmented"] = True
    if args.command in ("route", "load") and args.capability is not None:
        params["capabilities"] = args.capability
    if args.command == "load":
        for key in ("query", "implementation_id"):
            if getattr(args, key):
                params[key] = getattr(args, key)
    return service.call(args.command, params)


def main(argv=None, *, installed_home=None):
    args = parser(default_home=installed_home).parse_args(argv)
    try:
        result = execute(args, installed_home=installed_home)
    except (KeyError, TypeError, ValueError, OSError, RuntimeError, sqlite3.Error) as e:
        print(json.dumps({"schema": 1, "error": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 1
    if result is not None:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
