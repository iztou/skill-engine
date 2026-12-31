"""Real local catalog, one temporary workspace, six sources, no external model."""
import asyncio
from collections import Counter
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import re
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread

from replay_services import ENGINE, ROOT, ClientSession, StdioServerParameters, stdio_client, http
from replay_gateway import Model, gateway, post


async def exercise(opts, control, server):
    args = StdioServerParameters(command=ENGINE, args=["mcp", *opts], cwd=ROOT)
    task = "查一下模型排名"
    q = {"query":task}
    with http(opts) as api, gateway(server, *opts) as port:
        async with stdio_client(args) as (reader,writer):
            async with ClientSession(reader,writer) as client:
                await client.initialize()
                for decision in ("select", "blocked"):
                    if decision == "blocked":
                        control("rules", agent="generic", revision=0, changes={"modeldial":"disabled"})
                    cli = json.loads(subprocess.check_output([ENGINE,"route",task,*opts]))
                    mcp = await client.call_tool("skill_route",q)
                    debug = control("debug",agent="generic",**q)
                    for r in (cli,api("route",q),mcp.structuredContent,debug):
                        assert r["decision"] == decision
                        assert r.get("selected") == ("modeldial" if decision == "select" else None)
                    out = subprocess.check_output([ENGINE,"hook","--format","filter",*opts],input=task,text=True)
                    post(port, "/v1/responses", {"model":"loopback","input":task,"stream":True})
                    for value in [out,server.received[-1][1]["input"]]:
                        if decision == "select":
                            assert 'skill="modeldial"' in value
                        else:
                            assert value == task
    stats = control("stats")
    assert stats["total"] == 12 and stats["hits"] == 6 and stats["decisions"]["blocked"] == 6
    counts = Counter(row["source"] for row in control("records")["items"])
    assert counts == dict.fromkeys(["debug","cli","mcp","http","hook","proxy"],2)
    print("OK",dict(counts),stats["decisions"])


def main():
    with TemporaryDirectory() as folder, ThreadingHTTPServer(("127.0.0.1",0),Model) as server:
        opts = ["--workspace",folder]
        server.received = []
        thread = Thread(target=server.serve_forever,daemon=True)
        thread.start()
        p = subprocess.Popen([ENGINE,"console",*opts],stderr=subprocess.PIPE,text=True)
        try:
            port, token = re.search(r"127[.]0[.]0[.]1:(\d+)/#(\S+)",p.stderr.readline()).groups()
            def control(op, **data):
                c = HTTPConnection("127.0.0.1",int(port),timeout=15)
                try:
                    c.request("POST","/api/"+op,json.dumps(data),
                              {"Content-Type":"application/json","Authorization":"Bearer "+token})
                    res = c.getresponse()
                    assert res.status == 200
                    return json.loads(res.read())
                finally:
                    c.close()
            asyncio.run(exercise(opts, control, server))
        finally:
            p.terminate()
            p.wait(timeout=10)
            p.stderr.close()
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
