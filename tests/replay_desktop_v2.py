"""Opt-in real Codex desktop acceptance. Requires the two existing trusted commands.

No hook installation. Use --smoke for a disposable, two-guide connection check.
The first-run report is exclusive. Thread IDs live only in the private recovery
directory and are never copied into the aggregate report.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import time

from skill_engine import choice_usage, desktop_session as bridge, local_ipc
from skill_engine.hooks import MARK, END
from skill_engine.resident import Runtime, bound_server
from skill_engine.sections import body_of, split_guide, _safe
from skill_engine.service import Service
from skill_engine.workspace import Workspace, WorkspaceView
from test_desktop_v2_cases import CASES, DIGEST

ROOT = Path(__file__).resolve().parents[1]
SMOKE = dict(id="probe", group="choice",
             query="本次仅做本地连接自测。两种临时指南 demo-copper 和 demo-tin 中，请用当前任务的选择接口读 demo-copper。只返回其中的自检颜色。",
             targets=[dict(skill="demo-copper",label="")])


def known_targets(service):
    result = {}
    catalog = service.router().catalog
    for family in catalog.dynamic.values():
        for candidate in family:
            source = candidate[0]
            if candidate[3].get("unavailable"):
                continue
            doc = catalog.read_implementation(candidate,"SKILL.md",None)
            result[(source.name, source.variant["label"])] = (
                catalog.implementation_id(candidate), split_guide(body_of(doc["content"]))
            )
    return result


def contains(value, text):
    if isinstance(value, str):
        if text in value:
            return True
        if value.startswith(("{","[")):
            try:
                return contains(json.loads(value),text)
            except (ValueError,RecursionError):
                pass
    if isinstance(value, dict):
        return any(contains(v,text) for v in value.values())
    if isinstance(value, list):
        return any(contains(v,text) for v in value)
    return False


def expired(*_):
    raise TimeoutError("desktop turn deadline")


class Client:
    def __init__(self, executable):
        self.process = subprocess.Popen([executable,"app-server"],stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
        self.mid = 0
        self.thread = ""
        self.reset()
        self.call("initialize",dict(clientInfo=dict(name="skill_engine_acceptance",title="Skill Engine",version="2"),
                                    capabilities={"experimentalApi":True}))
        self.send({"method":"initialized"})

    def reset(self):
        self.record = dict(status="not_started", tools=[], hook_status="", hook_ms=0)
        self.replies, self.outputs, self.hook_blocks = [], {}, []
        self.calls, self.completed, self.order = {}, {}, None
        self.actual_texts = []

    def send(self, value):
        self.process.stdin.write(json.dumps(value,ensure_ascii=False)+"\n")
        self.process.stdin.flush()

    def call(self, method, params):
        self.mid += 1
        self.send(dict(id=self.mid,method=method,params=params))
        for line in self.process.stdout:
            message = json.loads(line)
            if message.get("id") == self.mid and "method" not in message:
                if "error" in message:
                    raise RuntimeError(method+" "+str(message["error"].get("code")))
                return message["result"]
            self.handle(message)
        raise RuntimeError("desktop runtime disconnected")

    def dynamic(self, data):
        p = data["params"]
        started = time.monotonic()
        if p["threadId"] != self.thread or p["tool"] not in {"skill_choose","skill_decline"}:
            raise PermissionError("unregistered tool")
        try:
            result = bridge.select(self.bound,p["tool"],p["arguments"])
            success = True
        except (ValueError,PermissionError):
            result = dict(context="",status="unavailable")
            success = False
        text = result["context"] or result["status"]
        call = p["callId"]
        self.calls[call] = result
        self.record["tools"].append(dict(tool=p["tool"],status=result["status"],
            ms=round(1000*(time.monotonic()-started),2),bytes=result.get("bytes",0),parts=result.get("parts",[])))
        if p.get("supportedResultFormat") == "structuredContent":
            response = dict(success=True,structuredContent={"context":text}) if success else dict(
                success=False,errorMessage=text)
        else:
            response = dict(success=success,contentItems=[{"type":"inputText","text":text}])
        self.send(dict(id=data["id"],result=response))

    def handle(self, message):
        p = message.get("params",{})
        name = message.get("method")
        if name == "item/tool/call":
            return self.dynamic(message)
        if name and "id" in message:
            self.send(dict(id=message["id"],error=dict(code=-32601,message="not available in read-only test")))
            return
        if p.get("threadId") != self.thread or not self.thread:
            return
        if name == "hook/completed":
            run = p["run"]
            if run["eventName"] == "userPromptSubmit" and run["displayOrder"] == self.order:
                self.record.update(hook_ms=run["durationMs"],hook_status=run["status"])
                self.hook_blocks.extend(x["text"] for x in run["entries"] if x["kind"]=="context" and MARK in x["text"])
        elif name == "item/completed":
            item = p["item"]
            if item["type"] == "agentMessage":
                self.replies.append(item["text"])
            if item["type"] == "dynamicToolCall":
                self.completed[item["id"]] = item
        elif name == "turn/completed":
            self.record["status"] = p["turn"]["status"]

    def submit(self, query):
        start = time.monotonic()
        self.record["status"] = "running"
        self.call("turn/start",dict(threadId=self.thread,input=[dict(type="text",text=query,text_elements=[])]))
        while self.record["status"] == "running":
            line = self.process.stdout.readline()
            if not line:
                raise RuntimeError("turn stream ended")
            self.handle(json.loads(line))
        self.record.update(turn_ms=round(1000*(time.monotonic()-start),1), answered=bool(self.replies))

    def evidence(self):
        """Only inspect the transcript of this new synthetic test, never another thread."""
        path = self.call("thread/read",dict(threadId=self.thread))["thread"].get("path")
        if not path or self.thread not in Path(path).name:
            raise ValueError("test transcript unavailable")
        stored, outputs = [], []
        with Path(path).open() as f:
            for line in f:
                data=json.loads(line)
                if data["type"] != "response_item":
                    continue
                obj=data["payload"]
                if obj.get("role") == "developer":
                    stored.extend(x.get("text","") for x in obj.get("content",[]) if MARK in x.get("text",""))
                if obj.get("type") in ("function_call_output","custom_tool_call_output"):
                    outputs.append(obj.get("output", ""))
        body = ""
        if len(self.hook_blocks)==1:
            block=self.hook_blocks[0]
            body=block[block.index(MARK):block.rindex(END)+len(END)]
        self.record["first_bytes"] = len(body.encode())
        self.record["stored_context"] = (sum(t.count(body) for t in stored)==1 if body else not stored)
        self.record["one_envelope"] = len(self.hook_blocks)<=1
        self.actual_texts = [body] if body else []
        for call, result in self.calls.items():
            text = result.get("context")
            if not text:
                continue
            # A request alone is not a receipt. Require the exact returned string
            # in the host's completed call or its actual model-visible tool output.
            observed = contains(self.completed.get(call),text) or contains(outputs,text)
            if observed:
                self.actual_texts.append(text)
                if result.get("receipt"):
                    choice_usage.confirm_read(self.bound.workspace.events.path,result["receipt"],text)
        self.record.update(completed_tools=len(self.completed),tool_outputs=len(outputs))

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=4)


@contextmanager
def isolated(root, home, slot, project, smoke):
    work = Workspace(slot/".console")
    work.register("codex")
    if not smoke:
        snapshot = WorkspaceView(root/".console").snapshot("codex")
        if not snapshot["enabled"]:
            raise PermissionError("desktop is paused")
        shutil.copyfile(root/".console/sources.toml", work.root/"sources.toml")
        if (root/".console/versions").is_dir():
            shutil.copytree(root/".console/versions",work.root/"versions",symlinks=True)
        work.change("codex",0,changes=snapshot["rules"])
    service = Service(home,"codex",workspace=work,source="desktop",
                      model=root/".models/mini",cache=slot/".cache")
    service.project = project
    runtime = Runtime(service)
    with bound_server(local_ipc.endpoint(slot),runtime) as server:
        th = Thread(target=server.serve_forever,args=(.05,),daemon=True)
        th.start()
        try:
            yield service,runtime
        finally:
            server.shutdown()
            th.join()
            from skill_engine.choice_store import set_enabled
            set_enabled(work,False)


def assess(case, client, dbrow, versions):
    result=client.record
    targets={(item["skill"],item["label"]) for item in case["targets"]}
    co=dbrow["cooperation"]
    delivered, shown, choices = set(), [], 0
    exact = True
    for group in co["groups"]:
        for item in group["candidates"]:
            key=(item["skill"],item["label"])
            shown.append(key)
            if item["status"] != "selected" or not item["verified_bytes"]:
                continue
            delivered.add(key)
            choices += int(group["decision"]=="ambiguous")
            if case["id"]=="probe":
                exact &= any("teal" in text for text in client.actual_texts)
            else:
                version, pages = versions.get(key,("",[]))
                parts = group["parts"] + [n for read in item["reads"] if read["state"]=="verified" for n in read["parts"]]
                exact &= bool(parts and version==item["implementation"] and len(set(parts))==len(parts))
                for n in parts:
                    if not 1 <= n <= len(pages) or not any(_safe(pages[n-1].text.strip()) in text
                                                           for text in client.actual_texts):
                        exact = False
    result.update(id=case["id"], group=case["group"], decision=dbrow["decision"], reason=dbrow["reason"],
                  elapsed_ms=dbrow["elapsed_ms"], delivered=sorted(delivered),shown=shown,
                  actual_choices=choices, exact=exact,
                  groups=[dict(decision=g["decision"], reason=g["reason"],initial_parts=g["parts"],
                               limited=g.get("limited"), reads=[dict(part=r["part"],parts=r["parts"],bytes=r["bytes"],
                                 state=r["state"]) for i in g["candidates"] for r in i["reads"]]) for g in co["groups"]])
    result.update({k:co[k] for k in ("source_bytes","verified_bytes","returned_bytes","summary_bytes",
        "initial_bytes","extra_bytes","pending_bytes","unverified_reads","index_bytes","saved_bytes")})
    ok=(result["status"]=="completed" and result["answered"] and result["hook_status"]=="completed"
        and result["stored_context"] and result["one_envelope"] and exact and targets==delivered
        and result["first_bytes"]==co["initial_bytes"]<=6000 and co["extra_bytes"]<=12000
        and not (co["pending_bytes"] or co["returned_bytes"] or co["unverified_reads"]))
    if case["group"]=="choice":
        ok &= choices==1 and len(shown)==2 and co["summary_bytes"]>0
    elif not targets:
        ok &= not (co["initial_bytes"] or co["extra_bytes"] or shown)
        if case["group"]=="blocked":
            ok &= dbrow["decision"]=="blocked"
    result["ok"]=bool(ok)


def mark_event(work,before):
    from skill_engine.observations import annotate
    from types import SimpleNamespace
    events=work.events.page()
    if events["total"] != before+1:
        return None
    event=events["items"][0]
    annotate(SimpleNamespace(work=work),"mark_traffic",dict(agent="codex",ids=[event["id"]],traffic="test"))
    return event


def recover_counts(record,work,before):
    """Capture partial counters after a failed turn without inferring delivery."""
    event=mark_event(work,before)
    if event and (co:=event.get("cooperation")):
        record.update({k:co[k] for k in choice_usage.FIELDS if k.endswith("_bytes") or k=="unverified_reads"})
        record.update(decision=event["decision"],reason=event["reason"],elapsed_ms=event["elapsed_ms"])


def run_case(c,case,root,slot,service,runtime,out,versions):
    c.reset()
    signal.alarm(90)
    params = dict(cwd=str(service.project),sandbox="read-only",approvalPolicy="never",
                  historyMode="paginated",dynamicTools=bridge.definitions())
    if case.get("context"):
        params["developerInstructions"]=case["context"]
    start=c.call("thread/start",params)
    c.thread=start["thread"]["id"]
    c.record["model"]=start.get("model","")
    with (out/"created-threads").open("a") as f:
        print(c.thread,file=f)
    print("start",case["id"],flush=True)
    work=service.workspace
    before=None
    try:
        hooks=c.call("hooks/list",dict(threadId=c.thread))["data"][0]["hooks"]
        for binary in ("codex-desktop","codex-section-receipt"):
            hook=next(h for h in hooks if h.get("command")==str(root/binary))
            if hook.get("trustStatus")!="trusted" or not hook.get("enabled"):
                raise PermissionError("expected trusted desktop command")
            if binary=="codex-desktop":
                c.order=hook["displayOrder"]
        if case.get("disabled"):
            work.change("codex",work.snapshot("codex")["revision"],changes={case["disabled"]:"disabled"})
        c.bound=bridge.connect(service,c.thread)
        runtime.service=c.bound
        before=work.events.page()["total"]
        with bridge.bind(root,slot,c.thread):
            signal.alarm(210)
            c.submit(case["query"])
            c.evidence()
        signal.alarm(30)
        event=mark_event(work,before)
        if not event:
            raise RuntimeError("expected one isolated event")
        assess(case,c,event,versions)
        if case["id"]=="probe":
            print("color",any("teal" in z.lower() for z in c.replies),flush=True)
    except Exception as exc:
        c.record.update(id=case["id"],group=case["group"],ok=False,infra=type(exc).__name__)
        print("infrastructure",case["id"],type(exc).__name__,flush=True)
        if before is not None:
            recover_counts(c.record,work,before)
    finally:
        runtime.service=service
        signal.alarm(22)
        try:
            c.call("thread/archive",dict(threadId=c.thread))
            c.record["archived"]=True
        except Exception as exc:
            c.record.update(archived=False,infra=type(exc).__name__,ok=False)
        signal.alarm(0)
        if case.get("disabled"):
            work.change("codex",work.snapshot("codex")["revision"],changes={case["disabled"]:"on_demand"})
        c.thread=""
        (out/(case["id"]+".json")).write_text(json.dumps(c.record,ensure_ascii=False,indent=2)+"\n")
        print("completed",case["id"],c.record["ok"],c.record.get("delivered"),
              c.record.get("hook_status"),c.record.get("first_bytes"),c.record.get("extra_bytes"),
              c.record.get("archived"),flush=True)
    return c.record


def remaining(cases, folder):
    """A timeout is still a first attempt. Never repeat or overwrite a prior row."""
    paths = sorted(folder.glob("D*.json"))
    ids = (folder/"created-threads").read_text().splitlines()
    if not paths or len(set(ids)) != len(ids) or len(ids) != len(paths) or len(paths) >= len(cases):
        raise ValueError("incomplete journal or no cases left")
    for case, path in zip(cases,paths):
        row = json.loads(path.read_text())
        if (path.stem != case["id"] or row["id"] != case["id"] or row["group"] != case["group"]
                or not row["archived"] or (not case["targets"] and
                    (row.get("first_bytes") or row.get("initial_bytes") or row.get("shown")))):
            raise ValueError("inspect earlier attempt before continuing")
    return cases[len(paths):]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--checkout",type=Path,default=ROOT)
    p.add_argument("--out",type=Path,required=True)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke",action="store_true")
    mode.add_argument("--first",action="store_true")
    mode.add_argument("--continue-from",type=Path,help="Skip all previously attempted cases, including failures.")
    mode.add_argument("--recheck",nargs="+",help="Explicit IDs for a separate follow-up, never included in first run.")
    args=p.parse_args()
    os.umask(0o077)
    executable=Path(os.environ["CODEX_APP_RUNTIME_CLI_PATH"])
    if not executable.is_file() or ".app/Contents/" not in str(executable):
        raise SystemExit("desktop runtime required")
    if sha256(CASES.read_bytes()).hexdigest()!=DIGEST:
        raise SystemExit("task corpus changed")
    cases=[SMOKE] if args.smoke else json.loads(CASES.read_text())
    if args.continue_from:
        cases=remaining(cases,args.continue_from)
    if args.recheck:
        cases=[case for case in cases if case["id"] in args.recheck]
        if not cases or len(cases)!=len(args.recheck):
            p.error("invalid or repeated recheck ID")
    args.out.mkdir(mode=0o700)
    root=args.checkout.resolve()
    slot=bridge.create_slot(root)
    (args.out/"private-slot").write_text(slot.name)
    signal.signal(signal.SIGALRM,expired)
    rows=[]
    with TemporaryDirectory(prefix="skill-session-") as temp:
        project=Path(temp).resolve()
        home=Path.home()/".skills-manager"
        if args.smoke:
            from test_cooperation import library
            home=library(args.out/"home",**{"demo-copper":"Connection color is teal.",
                                           "demo-tin":"Connection color is red."})
        with isolated(root,home,slot,project,args.smoke) as (service,runtime):
            versions=known_targets(service)
            client=Client(executable)
            try:
                for case in cases:
                    row=run_case(client,case,root,slot,service,runtime,args.out,versions)
                    rows.append(row)
                    if row.get("infra") or not row["archived"] or row["status"]!="completed":
                        break
                    if not case["targets"] and (row["first_bytes"] or row.get("shown")):
                        break
                stats=service.workspace.events.stats(traffic="test")
                totals=stats.get("cooperation",{})
                measured = [r for r in rows if "initial_bytes" in r]
                if stats["total"] != len(measured) or any(totals[k]!=sum(r[k] for r in measured)
                    for k in ("initial_bytes","summary_bytes","extra_bytes","verified_bytes","returned_bytes")):
                    raise RuntimeError("statistics mismatch")
            finally:
                client.close()
    groups=Counter(r["group"] for r in rows if r.get("ok"))
    mode="connection" if args.smoke else "recheck" if args.recheck else "continuation" if args.continue_from else "first"
    report=dict(frozen=DIGEST,mode=mode,results=rows,
                passed=dict(groups),accounting=totals,archived=sum(r["archived"] for r in rows))
    (args.out/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    print(dict(groups),flush=True)


if __name__=="__main__":
    main()
