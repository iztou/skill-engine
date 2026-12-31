"""Read a demo guide in a hybrid turn and review it in a disposable console."""
import argparse
from contextlib import chdir
import json
import os
from pathlib import Path
import shutil
import signal
import sys
from tempfile import TemporaryDirectory

DEMO = Path(__file__).resolve().parent
sys.path.insert(0, str(DEMO.parents[1]))

from skill_engine.cli import parser
from skill_engine.console import serve
from skill_engine.evaluation import page
from skill_engine.hybrid_runtime import Pool, overview
from skill_engine.lifecycle import install
from skill_engine.local_ipc import VERSION
from skill_engine.service import Service
from skill_engine.workspace import Workspace


TASK = "Find the publication rule in the release-notes guide."


def read_guide(service):
    # Run the resident session handler in this process. Only the host keeps the handles.
    pool = Pool(service)

    def send(action, **fields):
        return pool.dispatch(dict(v=VERSION, op="hybrid", action=action, **fields))

    session = send("open", cwd=str(service.project))["session"]
    try:
        preview = send("initial", session=session, prompt=TASK)
        for line in preview["context"].splitlines():
            name, reference, *_ = line.split()
            if name == "release-notes":
                return send("call", session=session, turn=preview["turn"], name="load_skill",
                            args=dict(reference=reference, focus="publishing"))["context"]
        raise RuntimeError("The preview did not offer release-notes")
    finally:
        send("close", session=session)


def run(root, check):
    library = shutil.copytree(DEMO / "skills", root / "skills", symlinks=True)
    home = root / "engine"
    workspace = root / "workspace"
    install(argparse.Namespace(home=home, library=library, workspace=workspace))
    work = Workspace(workspace)
    work.register("generic")
    guide = read_guide(Service(home, workspace=work))
    calls = overview(work.events)
    turns = page(work.events)["items"]
    if (calls.get("reads") != 1 or len(turns) != 1 or turns[0]["loaded"] != ["release-notes"]
            or "Return a draft without publishing it." not in guide):
        raise RuntimeError("Expected a recorded read of the publication rule")
    turn = turns[0]
    if check:
        print(json.dumps(dict(turns=calls["turns"], reads=calls["reads"], loaded=turn["loaded"],
                              state=turn["state"], evidence=turn["evidence"])))
        return

    print(TASK, guide, "Open the private link below. Choose Hybrid Routing, then Task Evaluation.\n"
          "Press Ctrl+C to stop and discard this workspace.", sep="\n\n", flush=True)
    serve(parser().parse_args(["console", "--home", str(home), "--workspace", str(workspace)]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true", help="print a JSON summary and exit without a server")
    options = cli.parse_args()
    if not options.check:
        # A background shell can pass SIG_IGN down to the demo. Let the console
        # handle SIGINT and unwind the temporary workspace in either launch mode.
        signal.signal(signal.SIGINT, signal.default_int_handler)
    with TemporaryDirectory(prefix="skill-engine-demo-") as directory, chdir(directory):
        root = Path.cwd()
        os.environ.update(HOME=str(root), CODEX_HOME=str(root / ".codex"))
        run(root, options.check)
