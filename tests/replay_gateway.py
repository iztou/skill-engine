"""Loopback end-to-end with real skill data. No external requests or registrations."""
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
import re
import subprocess
from threading import Thread

from replay_clients import ENGINE, ROOT, Model

PILOT = ROOT / "examples/pilot.toml"
QUERIES = json.loads((ROOT / "tests/tasks.json").read_text())["implicit/controls"]
TOKEN = "demo-client-123"


@contextmanager
def gateway(server, *options):
    env = {**os.environ, "SKILL_ENGINE_PROXY_TOKEN": TOKEN, "SKILL_ENGINE_UPSTREAM_KEY": "demo-provider"}
    proc = subprocess.Popen([ENGINE, "proxy", "--upstream", f"http://127.0.0.1:{server.server_port}/v1",
                             *options], stderr=subprocess.PIPE, text=True, env=env)
    try:
        line = proc.stderr.readline()
        match = re.search("127[.]0[.]0[.]1:([0-9]+)", line)
        assert match, line
        yield int(match[1])
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        proc.stderr.close()


def post(port, path, data):
    c = HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        c.request("POST", path, json.dumps(data),
                  {"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN})
        res = c.getresponse()
        assert res.status == 200 and res.read(), res.status
    finally:
        c.close()


def replay(server):
    for pilot in [False, True]:
        opts = ["--agent", "codex", "--mode", "guide", "--budget", "12000"]
        with gateway(server, *opts, *(["--policy", PILOT] if pilot else [])) as port:
            for path in ("/v1/responses", "/v1/chat/completions", "/v1/messages"):
                for query, want in QUERIES + [["把会议纪要翻译成英文，只给译文", ""]]:
                    body = {"model": "loopback", "stream": True}
                    if path.endswith("responses"):
                        body["input"] = query
                    else:
                        body["messages"] = [{"role": "user", "content": [{"type": "text", "text": query}]}]
                    post(port, path, body)
                    seen_path, seen = server.received[-1]
                    assert seen_path == path
                    if pilot and want:
                        ctx = seen["input"] if "input" in seen else seen["messages"][-1]["content"][-1]["text"]
                        assert f'<skill-engine-context skill="{want}">' in ctx and len(ctx) > 600
                        post(port, path, seen)
                        assert server.received[-1][1] == seen
                    else:
                        assert seen == body
            print("pilot", pilot, "12/12 routed or skipped as expected", flush=True)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Model) as srv:
        srv.received = []
        thread = Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            replay(srv)
        finally:
            srv.shutdown()
            thread.join()
