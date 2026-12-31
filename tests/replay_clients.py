"""Real CLI launches with isolated homes and a loopback-only test model. No live API keys."""
import json
from contextlib import closing
import os
from pathlib import Path
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skill_engine import local_ipc
from skill_engine.resident import Runtime, bound_server
from skill_engine.service import Service
from skill_engine.workspace import Workspace

ENGINE = ROOT / "engine"
QUESTION = "看看最新的编程模型服务质量有没有下滑？"
CONTROL = "请把明天见翻译成英文，只给译文。"
MARK = '<skill-engine-context skill="modeldial">'


class Model(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.server.received.append((self.path, data))
        # Never execute text from an arbitrary prompt or document. Our model
        # emits only this fixed test command, with validated reference and part.
        tool = None
        # Only the segmented CLI replay requests a synthetic tool turn.
        # The gateway and console replays share this model for plain replies.
        if getattr(self.server, "continue_once", False):
            self.server.continue_once = False
            text = json.dumps(data, ensure_ascii=False).replace(chr(92) + '"', '"')
            refs = set(re.findall("s1-[0-9a-f]{72}",text))
            final = re.search(r"Partial guide · (\d{1,5}) parts", text)
            if len(refs)==1 and final and MARK in text:
                args = [sys.executable, "-B", "-s", str(ROOT/"skill-engine.py"), "section",
                        refs.pop(), "N", "--agent", self.server.agent,
                        "--home", str(self.server.tmp), "--workspace",str(self.server.tmp/".console")]
                if shlex.join(args) in text:
                    args[6] = final[1]
                    command = shlex.join(args)
                    tool = dict(id="local-continuation", type="function",
                        function=dict(name="bash" if self.server.agent == "pi" else "Bash",
                                      arguments=json.dumps({"command":command})))
        delta = dict(role="assistant", content="OK")
        finish = "stop"
        if tool:
            delta = dict(role="assistant", tool_calls=[dict(index=0,**tool)])
            finish = "tool_calls"
        chunk = dict(id="chatcmpl-local", object="chat.completion.chunk", created=1,
                     model="loopback", choices=[dict(index=0, delta=delta,
                                                     finish_reason=None)])
        if data.get("stream"):
            first = json.dumps(chunk)
            chunk["choices"] = [{"index": 0, "delta": {}, "finish_reason": finish}]
            payload = f"data: {first}\n\ndata: {json.dumps(chunk)}\n\ndata: [DONE]\n\n"
            mime = "text/event-stream"
        else:
            if tool:
                delta["tool_calls"] = [tool]
            chunk.update(object="chat.completion", choices=[dict(index=0,message=delta,finish_reason=finish)])
            payload, mime = json.dumps(chunk), "application/json"
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload.encode())))
        self.end_headers()
        self.wfile.write(payload.encode())


def run(tmp, server, *, extra=None):
    env = {"HOME": str(tmp), "PATH": os.environ["PATH"], "LANG": "en_US.UTF-8",
           "XDG_CONFIG_HOME": str(tmp / "config"), "XDG_CACHE_HOME": str(tmp / "cache"),
           "KIMI_CODE_HOME": str(tmp / ".kimi-code"), "PI_OFFLINE": "1",
           "NO_PROXY": "127.0.0.1,localhost", "HTTPS_PROXY": "http://127.0.0.1:1",
           "HTTP_PROXY": "http://127.0.0.1:1", "NO_COLOR": "1", "ZDOTDIR": str(tmp)}
    with patch.dict(os.environ, env, clear=True):
        origin = tmp / "skills" / "modeldial"
        origin.mkdir(parents=True)
        (origin / "SKILL.md").write_text("# Signal\n" + "This is a local test entry.\n"*580
                                         + "## Last\nLocal continuation verified.")
        with closing(sqlite3.connect(tmp/"skills-manager.db")) as db, db:
            db.executescript("""
              CREATE TABLE skills (id,name,description,central_path,enabled,status);
              CREATE TABLE skill_tags(skill_id,tag);
              CREATE TABLE skill_targets(skill_id,tool,target_path,mode,status);
            """)
            db.execute("INSERT INTO skills VALUES ('uid','modeldial','查询模型评分与降级',?,1,'ok')",
                       (str(origin),))
        workspace = Workspace(tmp/".console")
        model = ROOT/".models"/"mini"
        service = Service(tmp, "codex", model=model, cache=tmp/"cache",
                          workspace=workspace, source="desktop")
        bundle = tmp / "local adapters"
        subprocess.run([ENGINE, "connect", "pi", "kimi", "dsh", "--out", bundle,
                        "--shared-root",tmp,"--segmented","--home",tmp,
                        "--workspace",workspace.root], env=env,cwd=tmp,check=True,stdout=subprocess.DEVNULL)
        with bound_server(local_ipc.endpoint(tmp), Runtime(service)) as ipc:
            thread = threading.Thread(target=ipc.serve_forever, args=(.05,), daemon=True)
            thread.start()
            try:
                clients(tmp, server, env, bundle)
                status = local_ipc.health(tmp)
                installed = [a for a in ("pi","kimi") if shutil.which(a)]
                assert status["pid"] == os.getpid() and status["model"] == "hybrid"
                assert (status["requests"], status["contexts"], status["injected"]) == (2*len(installed),len(installed),0)
                assert not (status["fail_open"] or status["errors"] or status["fallbacks"])
                for agent in installed:
                    row = status["agents"][agent]
                    assert (row["requests"],row["contexts"]) == (2,1), row
                    usage = workspace.events.stats(agent=agent)["usage"]
                    assert (usage["returned_count"],usage["returned_extra_count"],usage["count"]) == (1,1,0)
                    detail = workspace.events.page(agent=agent,loading="returned")["items"][0]
                    assert detail["reason"] == "semantic"
                    print(agent, "initial bytes",detail["returned"]["bytes"],
                          "section bytes",detail["returned"]["extra_bytes"])
                if len(installed) > 1:
                    assert status["cache"]["page_hits"] >= 1 and status["cache"]["hits"] >= 1
                print("Resident",json.dumps(status, sort_keys=True))
                if extra is not None:
                    extra(tmp,workspace,env)
            finally:
                ipc.shutdown()
                thread.join()


def clients(tmp, server, env, bundle):
    endpoint = f"http://127.0.0.1:{server.server_port}/v1"
    if shutil.which("pi"):
        agent = tmp / "pi"
        agent.mkdir()
        config = {"providers": {"local-test": {"baseUrl": endpoint, "api": "openai-completions",
                  "apiKey": "local-test-only", "models": [{"id": "loopback"}]}}}
        (agent / "models.json").write_text(json.dumps(config))
        cmd = [bundle / "pi-session", "--agent-dir", agent, "--offline", "--no-extensions",
               "--no-skills", "--tools","bash", "--no-context-files", "--no-session", "--no-mcp",
               "--no-approve", "--provider", "local-test", "--model", "loopback", "-p"]
        for question, expected in [(QUESTION, 1), (CONTROL, 0)]:
            check(cmd + [question], "Pi", tmp, env, server, expected)
    else:
        print("Pi skipped (CLI absent)")
    if shutil.which("kimi"):
        agent = tmp / ".kimi-code"
        agent.mkdir(exist_ok=True)
        config = f'''default_model = "local"
[providers.test]
type = "openai"
base_url = "{endpoint}"
api_key = "local-test-only"
[models.local]
provider = "test"
model = "loopback"
max_context_size = 64000
'''
        (agent / "config.toml").write_text(config + (bundle / "kimi.hooks.toml").read_text())
        for question, expected in [(QUESTION, 1), (CONTROL, 0)]:
            check(["kimi", "-m", "local", "-p", question], "Kimi", tmp, env, server, expected)
    else:
        print("Kimi skipped (CLI absent)")


def check(cmd, label, tmp, env, server, expected):
    server.received.clear()
    server.tmp, server.agent, server.continue_once = tmp, label.lower(), bool(expected)
    proc = subprocess.run(cmd, cwd=tmp, env=env, capture_output=True, text=True, timeout=45,
                          stdin=subprocess.DEVNULL)
    counts = [json.dumps(data, ensure_ascii=False).replace(chr(92) + '"', '"').count(MARK)
              for _, data in server.received]
    print(label, "exit", proc.returncode, "model requests", len(counts), "injections", counts, flush=True)
    if proc.returncode or expected not in counts:
        raise AssertionError((proc.stderr[-900:], proc.stdout[-320:]))
    assert max(counts) == expected
    if expected:
        text = json.dumps(server.received[0], ensure_ascii=False)
        refs = set(re.findall("s1-[0-9a-f]{72}",text))
        assert len(refs) == 1 and "Local continuation verified." not in text
        part = re.search(r"Partial guide · (\d+) parts",text)[1]
        tools = [m for _,data in server.received[1:] for m in data.get("messages",[]) if m["role"]=="tool"]
        assert len(tools) == 1 and "Local continuation verified." in str(tools[0]), str(tools)[:250]
        print(label,"native tool returned section",part,"to loopback model")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir="/tmp") as d, ThreadingHTTPServer(("127.0.0.1", 0), Model) as server:
        server.received = []
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            run(Path(d).resolve(), server)
        finally:
            server.shutdown()
            thread.join()
