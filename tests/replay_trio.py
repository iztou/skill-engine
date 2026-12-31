"""One real local process for three isolated CLI clients. All model traffic stays on loopback."""

from contextlib import contextmanager
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Thread

from replay_clients import CONTROL, ENGINE, MARK, Model, QUESTION, local_ipc, run
from replay_codex import Response


@contextmanager
def loopback(handler):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        server.received = []
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def codex(tmp, workspace, env):
    # Use the generated stdin adapter. No client-side Hook registration is necessary.
    with loopback(Response) as server:
        root = tmp / "cli-codex"
        config = root / ".codex"
        config.mkdir(parents=True)
        (config / "config.toml").write_text(f"""model_provider = "loop"
model = "gpt-5.4"
[model_providers.loop]
name = "loop"
base_url = "http://127.0.0.1:{server.server_port}/v1"
wire_api = "responses"
env_key = "FAKE_KEY"
[analytics]
enabled = false
""")
        clean = dict(env, CODEX_HOME=str(config), FAKE_KEY="local-only")
        subprocess.run(["git", "init", "-q"], cwd=root, env=clean, check=True)
        bundle = root / "adapters"
        subprocess.run(
            [
                ENGINE,
                "connect",
                "codex",
                "--out",
                bundle,
                "--shared-root",
                tmp,
                "--home",
                tmp,
                "--workspace",
                workspace.root,
                "--segmented",
            ],
            cwd=root,
            env=clean,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        for query, want in ((QUESTION, 1), (CONTROL, 0)):
            server.received.clear()
            task = subprocess.run(
                [bundle / "codex-run"],
                cwd=root,
                env=clean,
                input=query,
                text=True,
                capture_output=True,
                timeout=40,
            )
            assert task.returncode == 0 and server.received, task.stderr[-250:]
            counts = [str(body).count(MARK) for _, body in server.received]
            assert counts[0] == want and max(counts) == want, counts
            print("Codex real CLI · attached contexts", counts)
        status = local_ipc.health(tmp)
        assert status["pid"] == os.getpid() and status["model"] == "hybrid"
        assert (status["requests"], status["contexts"]) == (6, 3), status
        assert not (status["fail_open"] or status["timeouts"] or status["fallbacks"] or status["errors"])
        for name in ("pi", "kimi", "codex"):
            counts = status["agents"][name]
            stats = workspace.events.stats(agent=name)
            assert (counts["requests"], counts["contexts"], stats["total"], stats["hits"]) == (2, 1, 2, 1)
            assert stats["usage"]["returned_count"] == 1 and stats["usage"]["count"] == 0
        print("PASS · 3 CLI clients · 1 MiniLM process · 6 requests · 3 contexts · 0 errors or fallbacks")


if __name__ == "__main__":
    absent = [name for name in ("pi", "kimi", "codex") if not shutil.which(name)]
    if absent:
        raise SystemExit("Missing required clients: " + ", ".join(absent))
    with tempfile.TemporaryDirectory() as home, loopback(Model) as fake:
        run(Path(home).resolve(), fake, extra=codex)
