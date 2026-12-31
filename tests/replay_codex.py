"""Test the one-turn Codex launcher with a disposable Git repo and a loopback Responses endpoint."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from http.server import ThreadingHTTPServer

from replay_clients import ENGINE, Model, MARK, QUESTION


class Response(Model):
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.received.append((self.path, data))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        events = [
            {"type": "response.created", "response": {"id": "resp_local", "status": "in_progress",
                                                       "output": []}},
            {"type": "response.output_item.done", "output_index": 0,
             "item": {"type": "message", "id": "msg_local", "role": "assistant",
                      "content": [{"type": "output_text", "text": "OK"}]}},
            {"type": "response.completed", "response": {"id": "resp_local", "status": "completed",
                                                         "output": []}},
        ]
        for event in events:
            self.wfile.write(("event: " + event["type"] + "\ndata: " + json.dumps(event)
                              + "\n\n").encode())
        self.wfile.flush()


def check(root, server):
    config = root / ".codex"
    config.mkdir()
    (config / "config.toml").write_text(f'''model_provider = "loop"
model = "gpt-5.4"
[model_providers.loop]
name = "loop"
base_url = "http://127.0.0.1:{server.server_port}/v1"
wire_api = "responses"
env_key = "FAKE_KEY"
[analytics]
enabled = false
''')
    (root / "policy.toml").write_text('[agents.codex]\nmodeldial="on_demand"\n')
    env = {"PATH": os.environ["PATH"], "HOME": str(root), "CODEX_HOME": str(config),
           "FAKE_KEY": "local-only", "NO_PROXY": "127.0.0.1,localhost", "HTTPS_PROXY": "http://127.0.0.1:1"}
    subprocess.run(["git", "init", "-q"], cwd=root, env=env, check=True)
    subprocess.run([ENGINE, "connect", "codex", "--policy", root / "policy.toml",
                    "--model", ENGINE.parent / ".models/mini", "--cache", root / "vectors",
                    "--out", root / "bundle"],
                   check=True, stdout=subprocess.DEVNULL)
    proc = subprocess.run([root / "bundle/codex-run"], env=env, cwd=root, input=QUESTION, text=True,
                          capture_output=True, timeout=40)
    assert proc.returncode == 0, proc.stderr[-300:]
    assert server.received and str(server.received[0][1]).count(MARK) == 1
    print("Codex CLI, one-shot launcher:", server.received[0][0], "received modeldial once")


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Response) as server, tempfile.TemporaryDirectory() as d:
        server.received = []
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            check(Path(d).resolve(), server)
        finally:
            server.shutdown()
            thread.join()
