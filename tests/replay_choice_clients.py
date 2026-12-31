"""Real Pi and Kimi, isolated homes and a scripted loopback model. No autonomous scoring."""
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skill_engine import local_ipc
from skill_engine.resident import Runtime, bound_server
from skill_engine.service import Service
from skill_engine.source_editor import serialize
from skill_engine.source_registry import Registry
from skill_engine.workspace import Workspace

AGENTS = ("pi", "kimi")
CARTON = "请核对纸箱封条"
PALLET = "请检查托盘标签"
TRANSLATE = "把“请核对纸箱封条”翻译成英文，只给译文。"
FAMILIES = (("carton-check", "核对纸箱封条", ("North", "South")),
            ("pallet-check", "检查托盘标签", ("East", "West")))
CASES = {
    "probe": TRANSLATE,
    "menu_only": CARTON,
    "candidate": CARTON,
    "same_name": CARTON,
    "two_choices": CARTON + "；另一个独立任务是" + PALLET,
    "revoked": CARTON,
    "no_tool": CARTON,
    "translation": TRANSLATE,
}
FRAME = re.compile(r'<skill-engine-context .*?</skill-engine-context>', re.S)
REF = r'c2-[0-9a-f]{48}'


def isolated(tmp):
    return {"HOME": str(tmp), "PATH": os.environ["PATH"], "LANG": "en_US.UTF-8",
            "XDG_CONFIG_HOME": str(tmp/"config"), "XDG_CACHE_HOME": str(tmp/"cache"),
            "KIMI_CODE_HOME": str(tmp/".kimi-code"), "PI_OFFLINE": "1", "TMPDIR": str(tmp),
            "NO_PROXY": "127.0.0.1,localhost", "HTTPS_PROXY": "http://127.0.0.1:1",
            "HTTP_PROXY": "http://127.0.0.1:1", "NO_COLOR": "1", "ZDOTDIR": str(tmp)}


def connect(tmp, work):
    bundle = tmp / "local adapters"
    subprocess.run([ROOT/"engine", "connect", *AGENTS, "--cooperative", "--out", bundle,
                    "--home", tmp, "--workspace", work.root, "--shared-root", tmp],
                   cwd=tmp, stdout=subprocess.DEVNULL, check=True)
    for name in AGENTS:
        assert os.access(bundle/(name+"-choice"), os.X_OK)
    return bundle


def catalog(tmp, work):
    (tmp/"skill-engine.json").write_text(json.dumps(dict(schema=1, type="directory",
                                                        library="skills", workspace=str(work.root))))
    (tmp/"skills").mkdir()
    rows = []
    for agent in AGENTS:
        for name, phrase, labels in FAMILIES:
            for label in labels:
                origin = tmp/"fixtures"/agent/label
                origin.mkdir(parents=True)
                body = (f"---\nname: {name}\ndescription: Regional procedure for {label}\n---\n"
                        f"# Procedure\nCHECKPOINT_{agent}_{label}\n")
                if label == "South":
                    body += "Validate each item before delivery.\n"*210 + "\n## End\nFINAL_CHECKPOINT\n"
                (origin/"SKILL.md").write_text(body)
                rows.append(dict(name=name, provider="fixture", path=str(origin), root=str(origin),
                                 kind="external", dynamic=True, agents=[agent], hosts=[], label=label,
                                 guide_sha256=sha256(body.encode()).hexdigest(), intents=[label],
                                 tasks=[phrase], requires=[]))
    (work.root/"sources.toml").write_bytes(serialize(Registry.read(work), rows, 0, "add"))


def commands(tmp, bundle, endpoint):
    agent = tmp/"pi"
    agent.mkdir()
    provider = dict(baseUrl=endpoint, api="openai-completions", apiKey="local-only", models=[dict(id="loopback")])
    (agent/"models.json").write_text(json.dumps({"providers":{"test":provider}}))
    pi = [bundle/"pi-session", "--agent-dir", agent, "--offline", "--no-extensions", "--no-skills",
          "--no-context-files", "--no-session", "--no-mcp", "--no-approve", "--provider", "test",
          "--model", "loopback"]
    kimi = tmp/".kimi-code"
    kimi.mkdir(exist_ok=True)
    (kimi/"config.toml").write_text(f'''default_model = "local"
[providers.test]
type = "openai"
base_url = "{endpoint}"
api_key = "local-only"
[models.local]
provider = "test"
model = "loopback"
max_context_size = 64000
''' + (bundle/"kimi.hooks.toml").read_text())
    result = {}
    for tool in (True, False):
        profile = tmp/("reader.md" if tool else "observer.md")
        profile.write_text("---\nname: replay\ndescription: Local replay\ntools: " +
                           ("[Bash]" if tool else "[]") + "\n---\nGive a short response.")
        result["kimi",tool] = ["kimi", "-m", "local", "--agent-file", profile, "-p"]
        result["pi",tool] = pi + (["--tools","bash"] if tool else ["--no-tools"]) + ["-p"]
    return result


@contextmanager
def live(manager):
    with manager as server:
        thread = threading.Thread(target=server.serve_forever, args=(.05,), daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def flatten(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text","") for b in content if isinstance(b, dict))


def tool_json(text):
    # CLI adapters may wrap stdout with a status or a closing line.
    pos = text.find("{")
    assert pos >= 0, "native tool did not return JSON"
    return json.JSONDecoder().raw_decode(text[pos:])[0]


class Turn:
    """Only fixed local commands are allowed. Nothing from a prompt is run as shell code."""
    def __init__(self, work, bundle, agent, case):
        self.work, self.agent, self.case = work, agent, case
        self.exe = str(bundle/(agent+"-choice"))
        self.tool = "bash" if agent == "pi" else "Bash"
        self.refs, self.reads, self.proof = {}, [], None
        self.tool_bytes = []
        self.error, self.requests, self.initial = None, 0, ""

    def first(self, data):
        offered = {tool["function"]["name"] for tool in data.get("tools", [])}
        assert (self.tool in offered) == (self.case != "no_tool"), "unexpected native tool set"
        request = "\n".join(flatten(m.get("content") or "") for m in data["messages"])
        assert "CHECKPOINT" not in request and not re.search(r"[pq]2-[a-f0-9]{48}", request)
        self.initial = "\n".join(FRAME.findall(request))
        if self.case in ("probe", "translation", "no_tool"):
            assert not self.initial and not re.search(REF, request)
            return ["probe"] if self.case == "probe" else None
        for name, _, labels in FAMILIES[:2 if self.case == "two_choices" else 1]:
            for label in labels:
                row = re.search(r"- "+name+" · "+label+r": [^\n]+\n  ([^\n]+)", self.initial)
                assert row, "missing same-name alternative"
                exe, ref, operation = shlex.split(row[1])
                assert exe == self.exe and re.fullmatch(REF, ref) and operation == "start"
                self.refs[label] = ref
        assert len(set(self.refs.values())) == len(re.findall(REF, request)) == len(self.refs)
        if self.case == "menu_only":
            return None
        if self.case == "revoked":
            # Revoke after the menu reaches the model but before its first tool request.
            self.work.change(self.agent, self.work.snapshot(self.agent)["revision"],
                             changes={"carton-check":"disabled"})
        choice = "South" if self.case == "candidate" else "North"
        return [self.refs[choice], "start"]

    def next_action(self, data):
        self.requests += 1
        if self.requests == 1:
            return self.first(data)
        tools = [m for m in data["messages"] if m["role"] == "tool"]
        assert len(tools) == self.requests - 1 <= 2
        raw = flatten(tools[-1]["content"])
        self.tool_bytes.append(len(raw.encode()))
        if self.case == "probe":
            reply = tool_json(raw)
            if len(tools) == 1:
                assert re.fullmatch(r"p2-[a-f0-9]{48}", reply["reference"])
                return [reply["reference"], "start"]
            assert reply["status"] == "ready" and re.fullmatch(r"q2-[a-f0-9]{48}", reply["proof"])
            self.proof = reply["proof"]
            return None
        if self.case == "revoked" or (self.case == "same_name" and len(tools) == 2):
            assert "CHECKPOINT" not in raw and not FRAME.search(raw)
            assert re.search(r"unavailable|denied|blocked|forbidden", raw, re.I), "expected explicit denial"
            return None
        result = tool_json(raw)
        text = result["context"]
        expect = (("South" if len(tools)==1 else None) if self.case=="candidate" else
                  ("North" if len(tools)==1 else "West"))
        assert result["status"] == "returned" and len(text.encode()) == result["bytes"] > 0
        assert result["remaining"] == 12000 - sum(r["bytes"] for r in self.reads) - result["bytes"]
        if expect:
            assert result["label"] == expect and f"CHECKPOINT_{self.agent}_{expect}" in text
            assert text.count("CHECKPOINT") == 1 and "FINAL_CHECKPOINT" not in text
        else:
            assert result["label"] == "South" and "FINAL_CHECKPOINT" in text
        self.reads.append(dict(label=result["label"], parts=result["parts"], bytes=result["bytes"]))
        if len(tools) == 2:
            return None
        if self.case == "candidate":
            final = re.search(r"Partial guide · (\d+) parts", text)
            assert final and int(final[1]) not in result["parts"]
            hint = shlex.join([self.exe, self.refs["South"], "N"])
            assert hint in text, "selected guide lost the host-specific page command"
            return [self.refs["South"], final[1]]
        if self.case == "same_name":
            return [self.refs["South"], "start"]
        if self.case == "two_choices":
            return [self.refs["West"], "start"]

    def measure(self, event):
        assert event["agent"] == self.agent and event["source"] == "hook"
        c = event["cooperation"]
        initial = len(self.initial.encode())
        extra = sum(r["bytes"] for r in self.reads)
        assert c["summary_bytes"] == c["initial_bytes"] == initial <= 6000
        assert c["extra_bytes"] == c["returned_bytes"] == extra <= 12000
        assert c["read_count"] == c["unverified_reads"] == len(self.reads)
        assert not c["verified_bytes"] and not c["pending_bytes"] and not c["initial_body_bytes"]
        assert c["tasks"] == (2 if self.case == "two_choices" else 1)
        assert c["candidates"] == len(self.refs)
        selected = [a["label"] for g in c["groups"] for a in g["candidates"] if a["status"]=="selected"]
        assert selected == list(dict.fromkeys(r["label"] for r in self.reads))
        assert c["selected"] == len(selected)
        observed = [dict(label=a["label"], parts=r["parts"], bytes=r["bytes"]) for g in c["groups"]
                    for a in g["candidates"] for r in a["reads"]]
        assert self.reads == observed
        if self.case == "menu_only":
            assert c["offered"] == 2 and not c["source_bytes"] and not self.reads
        if self.case == "same_name":
            assert [a["status"] for a in c["groups"][0]["candidates"]].count("unselected") == 1
        if self.case == "revoked":
            assert c["blocked"] >= 1
        if self.case == "no_tool":
            assert c["groups"][0]["reason"] == "cannot_choose"
        if self.case in ("translation", "probe"):
            assert c["groups"][0]["reason"] == "translation"
        return dict(model_requests=self.requests, native_shell=self.tool if self.case!="no_tool" else None,
                    upstream_tool_payload_bytes=self.tool_bytes,
                    decision=event["decision"], reason=event["reason"],
                    denied_reads=int(self.case in ("same_name", "revoked")), references=len(self.refs),
                    page_hint_verified=self.case == "candidate",
                    upstream_summary_bytes=initial, upstream_reads=self.reads, event={k:c[k] for k in (
                        "tasks","summary_bytes","select_bytes","read_bytes","extra_bytes","source_bytes",
                        "verified_bytes","returned_bytes","unverified_reads","selected","blocked")})


class Loopback(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        turn = self.server.turn
        data = json.loads(self.rfile.read(int(self.headers["content-length"])))
        try:
            args = turn.next_action(data) if turn.error is None else None
        except Exception as exc:
            turn.error, args = exc, None
        message, reason = dict(role="assistant",content="OK"), "stop"
        if args:
            call = dict(id=f"local-{turn.requests}",type="function",
                        function=dict(name=turn.tool,arguments=json.dumps({"command":shlex.join([turn.exe,*args])})))
            if data.get("stream"):
                call["index"] = 0
            message, reason = dict(role="assistant",tool_calls=[call]), "tool_calls"
        chunk = dict(id="local", object="chat.completion", model="loopback", created=1)
        if data.get("stream"):
            chunk["object"] += ".chunk"
            frames = [dict(chunk, choices=[dict(index=0,delta=delta,finish_reason=finish)])
                      for delta,finish in ((message,None),({},reason))]
            body = "".join("data: "+json.dumps(row)+"\n\n" for row in frames)+"data: [DONE]\n\n"
            mime = "text/event-stream"
        else:
            body = json.dumps(dict(chunk,choices=[dict(index=0,message=message,finish_reason=reason)]))
            mime = "application/json"
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body.encode())))
        self.end_headers()
        self.wfile.write(body.encode())


def replay(tmp, work, bundle, server, agent, commands):
    proof, observations = None, {}
    for case, query in CASES.items():
        before = work.events.page(agent=agent)["total"]
        server.turn = turn = Turn(work, bundle, agent, case)
        env = dict(os.environ)
        if case not in ("probe","no_tool"):
            assert proof
            env["SKILL_ENGINE_READER_PROOF"] = proof
        cmd = commands[agent,case!="no_tool"]
        proc = subprocess.run([*cmd,query], cwd=tmp, env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=50)
        print(agent, case, "exit", proc.returncode, "model requests", turn.requests, flush=True)
        if turn.error:
            raise turn.error
        expected = {"translation":1, "no_tool":1, "menu_only":1, "revoked":2}.get(case, 3)
        assert not proc.returncode and turn.requests == expected
        rows = work.events.page(agent=agent)
        assert rows["total"] == before + 1, "expected one event per user turn"
        observations[case] = turn.measure(rows["items"][0])
        if case == "probe":
            proof = turn.proof
            assert proof
        if case == "revoked":
            work.change(agent, work.snapshot(agent)["revision"], changes={"carton-check":"on_demand"})
    return observations


def main():
    if not all(shutil.which(name) for name in AGENTS):
        raise SystemExit("Pi and Kimi are required for this replay")
    report = dict(schema=1, model="scripted loopback", autonomous=False, agents={}, versions={},
                  evidence="Upstream tool payload includes transport wrappers. Read bytes measure the context "
                           "field visible to the scripted model. Events count returns only, not confirmed injections.")
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        tmp = Path(folder).resolve()
        with patch.dict(os.environ, isolated(tmp), clear=True):
            work = Workspace(tmp/".console")
            bundle = connect(tmp, work)
            catalog(tmp, work)
            service = Service(tmp, "codex", model=ROOT/".models"/"mini", cache=tmp/"cache",
                              workspace=work, source="desktop")
            with live(ThreadingHTTPServer(("127.0.0.1",0), Loopback)) as server, \
                    live(bound_server(local_ipc.endpoint(tmp), Runtime(service))):
                cmds = commands(tmp, bundle, f"http://127.0.0.1:{server.server_port}/v1")
                for agent in AGENTS:
                    version = subprocess.check_output([agent, "--version"], cwd=tmp, text=True, timeout=10).strip()
                    report["versions"][agent] = re.search(r"[0-9]+(?:[.][0-9]+){2}", version)[0]
                    report["agents"][agent] = replay(tmp, work, bundle, server, agent, cmds)
                status = local_ipc.health(tmp)
                assert status["pid"] == os.getpid() and status["model"] == "hybrid"
                assert not (status["injected"] or status["fail_open"] or status["fallbacks"] or status["errors"])
                for agent in AGENTS:
                    assert status["agents"][agent]["requests"] >= len(CASES)
                report["resident"] = {k:status[k] for k in ("model","requests","contexts","errors","fallbacks")}
    if "--report" in sys.argv[1:]:
        path = ROOT/"reports/v2/clients.json"
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(json.dumps(report,indent=2)+"\n")
    print("Two real clients, one private MiniLM resident. Choices made by scripted loopback.")


if __name__ == "__main__":
    main()
