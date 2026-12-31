"""Create isolated, opt-in launchers and native fragments. Never merge with live settings."""
import json
import os
from pathlib import Path
import shlex
import shutil
import sys

from .policy import agent_id

KNOWN = ("codex", "claude", "kimi", "pi", "dsh")
STDIN = {"dsh": ["headless", "-"], "codex": ["exec", "-"], "claude": ["-p"]}

PI = r"""import { execFile } from "node:child_process";
export default function (pi) {
  pi.on("before_agent_start", async (event) => {
    if (event.messageType !== "user" || !event.prompt) return;
    const [exe, ...args] = __COMMAND__;
    const result = await new Promise(resolve => {
      const child = execFile(exe, args, {timeout: 15000, maxBuffer: 65536},
        (err, stdout) => resolve(err ? "" : stdout.trim()));
      child.stdin.on("error", () => {});
      child.stdin.end(JSON.stringify({prompt:event.prompt}));
    });
    if (result) return {message:{customType:"skill-engine",content:result,display:false}};
  });
}
"""


def command():
    root = Path(__file__).resolve().parents[1]
    if sys.argv[0].endswith(".pyz"):
        return [sys.executable, str(Path(sys.argv[0]).absolute())]
    if (root / "skill_engine/cli.py").is_file() and (root / "engine").is_file():
        # Keep the exact interpreter and retrieval mode of the issuing console.
        return [sys.executable, "-B", "-s", str(root / "skill-engine.py")]
    return [sys.executable, "-m", "skill_engine"]


def _reader(base, args, target):
    fixed = ["--hook-reader", "--agent", target, "--home", str(args.home.expanduser().resolve())]
    for key in ("workspace", "policy"):
        if path := getattr(args, key, None):
            fixed.extend(["--"+key, str(path.expanduser().resolve())])
    for key in ("capability", "allow"):
        for value in getattr(args,key,None) or ():
            fixed.extend(["--"+key,value])
    return """#!/bin/sh
set -eu
if [ "$#" = 1 ] && [ "$1" = probe ]; then exec %s; fi
[ "$#" = 2 ] || exit 2
if [ "$2" = decline ]; then exec %s -- "$1"; fi
exec %s --reader "$0" -- "$1" "$2"
""" % tuple(shlex.join([*base, action, *fixed]) for action in ("probe", "decline", "choose"))


def make_bundle(args):
    from .hooks import Context
    from .shared_runtime import host_profile
    segmented = getattr(args, "segmented", False)
    shared = getattr(args, "shared_root", None)
    capabilities = getattr(args, "capability", None)
    cooperative = getattr(args, "cooperative", False)
    Context(None, args.budget, args.mode, tuple(args.allow), segmented, capabilities, cooperative)
    if cooperative and not getattr(args, "workspace", None):
        if not shared:
            raise ValueError("a choice adapter needs a workspace")
        args.workspace = shared.expanduser().resolve() / ".console"
    if shared and (getattr(args, "policy", None) or getattr(args, "hints", None)):
        raise ValueError("shared Hook uses the resident workspace, omit --policy and --hints")
    names = [*args.targets] + ([args.agent] if args.agent else [])
    targets = list(dict.fromkeys(names or [a for a in KNOWN if shutil.which(a)]))
    for target in targets:
        if target != agent_id(target) and target not in KNOWN:
            raise ValueError("use a canonical agent ID")
        if target.startswith((".", "-")) or len(target) > 64:
            raise ValueError("invalid target")
    if not targets:
        raise ValueError("no client detected, pass an agent ID")
    base = command()
    opts = ["--home", str(args.home.expanduser().resolve()), "--budget", str(args.budget),
            "--mode", args.mode]
    if segmented:
        opts.append("--segmented")
    if shared:
        opts.extend(["--shared-root", str(shared.expanduser().resolve())])
    for capability in capabilities or []:
        opts.extend(["--capability", capability])
    for key in ("policy", "hints", "model", "cache", "workspace"):
        value = getattr(args, key, None)
        if value:
            opts.extend(["--" + key, str(value.expanduser().resolve())])
    for skill in args.allow:
        opts.extend(["--allow", skill])
    output = Path(os.path.abspath(args.out.expanduser())) if args.out else None
    files = {}
    clients = []
    for target in targets:
        executable = shutil.which(target)
        hook = [*base, "hook", "--agent", target, *opts]
        if cooperative:
            hook.append("--cooperative")
            if output:
                hook.extend(["--reader", str(output/(target+"-choice"))])
        style = target if target in ("codex", "claude", "kimi") else "text"
        native = [*hook, "--format", style]
        cmd = shlex.join(native)
        artifacts = {target + "-filter": "#!/bin/sh\nexec " + shlex.join(
            [*hook, "--format", "filter"]) + "\n"}
        if cooperative:
            artifacts[target + "-choice"] = _reader(base, args, target)
        if target in ("codex", "claude"):
            definition = {"type": "command", "command": cmd, "timeout": 15}
            config = {"hooks": {"UserPromptSubmit": [{"hooks": [definition]}]}}
            artifacts[target + ".hooks.json"] = json.dumps(config, indent=2) + "\n"
        elif target == "kimi":
            artifacts["kimi.hooks.toml"] = ('[[hooks]]\nevent = "UserPromptSubmit"\ntimeout = 15\n'
                                            + "command = " + json.dumps(cmd, ensure_ascii=False) + "\n")
        elif target == "pi":
            artifacts["pi-extension.mjs"] = PI.replace("__COMMAND__", json.dumps(native))
            if cooperative:
                artifacts["pi-extension.mjs"] = artifacts["pi-extension.mjs"].replace(
                    "{timeout: 15000", "{env: pi.getActiveTools?.().includes('bash') ? process.env : "
                    "{...process.env, SKILL_ENGINE_READER_PROOF:''}, timeout: 15000")
        if executable and target in STDIN:
            # Route the prompt on stdin, never interpolate its contents into shell source.
            artifacts[target + "-run"] = """#!/bin/sh
set -eu
[ "$#" = 0 ] || { echo "Pass the task on stdin" >&2; exit 2; }
dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
"$dir/%s-filter" > "$tmp"
exec 3< "$tmp"
rm -f "$tmp"
trap - EXIT
exec %s <&3 3<&-
""" % (target, shlex.join([executable, *STDIN[target]]))
        if executable and target in ("pi", "claude"):
            flags = ('-e "$dir/pi-extension.mjs"' if target == "pi"
                     else '--settings "$dir/claude.hooks.json"')
            artifacts[target + "-session"] = ('#!/bin/sh\nset -eu\n'
                'dir=$(CDPATH=\'\' cd -- "$(dirname -- "$0")" && pwd)\nexec '
                + shlex.quote(executable) + ' ' + flags + ' "$@"\n')
        files.update(artifacts)
        clients.append({"agent": target, "detected": bool(executable), "files": list(artifacts),
                        "host": host_profile(target, "hook")})
    if output:
        # One new directory only. Refuse any existing file, symlink or directory.
        output.mkdir(mode=0o700)
        for name, content in files.items():
            path = output / name
            with path.open("x", encoding="utf-8") as f:
                f.write(content)
            path.chmod(0o700 if content.startswith("#!") else 0o600)
    return {"schema": 1, "clients": clients, "output": str(output) if output else None,
            "preview": not output, "registered": False}
