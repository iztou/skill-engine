"""Manage only the current user's Skill Engine launchd job on macOS."""
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from skill_engine.local_ipc import health, endpoint

LABEL = "local.skill-engine.codex"
DOMAIN = f"gui/{os.getuid()}"
JOB = f"{DOMAIN}/{LABEL}"
PLIST = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")


def definition():
    return dict(Label=LABEL, ProgramArguments=[str(ROOT / ".venv/bin/python"), "-I", "-B",
                str(ROOT / "desktop_service.py"), "run"],
                RunAtLoad=True, KeepAlive=True, ThrottleInterval=10, ProcessType="Interactive")


def ctl(*args, check=True):
    return subprocess.run(["/bin/launchctl", *args], stdout=subprocess.DEVNULL,
                          stderr=None if check else subprocess.DEVNULL, check=check).returncode == 0


def active():
    return ctl("print", JOB, check=False)


def check_file():
    if PLIST.is_symlink() or (PLIST.exists() and plistlib.loads(PLIST.read_bytes()) != definition()):
        raise RuntimeError("refusing to modify a job from another installation")


def wait_for(ready):
    until = time.monotonic() + 18
    while time.monotonic() < until:
        if bool(health(ROOT)) == ready:
            return
        time.sleep(.12)
    raise RuntimeError("service readiness timeout, inspect launchctl print " + JOB)


def manage(action):
    if action == "run":
        from skill_engine.resident import run
        return run(ROOT)
    if action != "status":
        if sys.platform != "darwin":
            raise RuntimeError("launchd requires macOS")
        check_file()
        if not PLIST.exists():
            if active():
                raise RuntimeError("label already loaded by another installation")
            if action == "install":
                PLIST.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with PLIST.open("xb") as out:
                    plistlib.dump(definition(), out)
                PLIST.chmod(0o600)
            elif action != "uninstall":
                raise RuntimeError("run ./engine service install first")
        if action in ("stop", "uninstall", "restart") and active():
            ctl("bootout", JOB)
            wait_for(False)
        if action == "uninstall":
            PLIST.unlink(missing_ok=True)
        if action in ("start", "restart", "install"):
            if not active():
                ctl("bootstrap", DOMAIN, str(PLIST))
            wait_for(True)
    print(json.dumps(dict(installed=PLIST.is_file(), loaded=active(),
                         socket=str(endpoint(ROOT)), service=health(ROOT)), indent=2))


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("install","start","stop","restart","status","uninstall","run"):
        sys.exit("usage: ./engine service {install|start|stop|restart|status|uninstall|run}")
    try:
        manage(sys.argv[1])
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
