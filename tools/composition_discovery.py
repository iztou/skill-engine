#!/usr/bin/env python3
"""Read-only search/load adapter for Codex. Does not install or replace skill-discovery."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from skill_engine.service import Service
from skill_engine.workspace import WorkspaceView


def discover(service, args):
    router = service.router()
    if not router:
        raise PermissionError("Codex routing is paused")
    catalog = router.catalog
    skills = {s.id: s for s in catalog.skills}

    def metadata(uid):
        _, error, links = catalog.observe(skills[uid])
        location = "unlinked"
        for link in links:
            root = Path(link["path"]).parent
            location = "shared" if root == Path.home() / ".agents/skills" else "direct"
            if location == "direct":
                break
        return dict(visibility=location, different_path=bool(error),
                    codex_state="collision" if error else "linked" if links else "unlinked")

    def load(name, file="SKILL.md", lines=None, query=None):
        result = router.load(name, file=file, lines=lines, query=query)
        document = dict(name=result["name"], id=result["id"], **metadata(result["id"]), **result["document"])
        if "composition" in result:
            document["composition"] = result["composition"]
        return document

    if args.action == "load":
        return load(args.name, args.file, args.lines)
    # The Router checks disabled entries, pending publications and exact aliases.
    # Apply --missing-only before limiting. Never substitute a different exact match.
    rows = router.search(args.query, limit=max(1, len(skills)))["matches"]
    hits = []
    for row in rows:
        info = metadata(row["id"])
        if args.missing_only and info["codex_state"] != "unlinked":
            continue
        hits.append(dict(id=row["id"], name=row["name"], score=row["score"], summary=row["summary"], **info))
        if "composition" in row:
            hits[-1]["composition"] = row["composition"]
    result = dict(count=len(hits), matches=hits[:args.limit])
    if args.read and hits:
        decision = router.route(args.query)
        if decision.get("id") == hits[0]["id"]:
            result["document"] = load(decision["id"], query=args.query)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path.home() / ".skills-manager")
    parser.add_argument("--workspace", type=Path, help="existing console workspace with Codex policy")
    cmd = parser.add_subparsers(dest="action", required=True)
    search = cmd.add_parser("search")
    search.add_argument("query")
    search.add_argument("--read", action="store_true")
    search.add_argument("--missing-only", action="store_true")
    search.add_argument("--limit", type=int, choices=range(1, 11), default=3)
    load = cmd.add_parser("load")
    load.add_argument("name")
    load.add_argument("--file", default="SKILL.md")
    load.add_argument("--lines")
    args = parser.parse_args(argv)
    try:
        view = WorkspaceView(args.workspace) if args.workspace else None
        result = discover(Service(args.home, "codex", workspace=view), args)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
