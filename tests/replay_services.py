"""Optional real-library comparison: temporary MCP stdio, loopback API and standalone CLI."""
import asyncio
from contextlib import contextmanager
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import secrets
from statistics import median
import subprocess
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
ENGINE = str(ROOT / "engine")
PILOT = str(ROOT / "examples/pilot.toml")
CASES = json.loads((ROOT / "tests/phase2_tasks.json").read_text())
OLD = json.loads((ROOT / "tests/tasks.json").read_text())
REGRESSION = [item for group in OLD.values() for item in group]


@contextmanager
def http(options):
    token = secrets.token_hex(24)
    proc = subprocess.Popen([ENGINE, "http", "--port", "0", *options], cwd=ROOT, stderr=subprocess.PIPE,
                            text=True, env={**os.environ, "SKILL_ENGINE_TOKEN": token})
    try:
        line = proc.stderr.readline()
        match = re.search(r"http://127\.0\.0\.1:(\d+)", line)
        assert match, line
        port = int(match[1])

        def request(action, payload=None, status=200):
            conn = HTTPConnection("127.0.0.1", port, timeout=15)
            try:
                body = json.dumps(payload).encode() if payload is not None else None
                conn.request("POST" if body else "GET", "/v1/" + action, body,
                             {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
                res = conn.getresponse()
                data = json.loads(res.read())
                assert res.status == status, (res.status, data)
                return data
            finally:
                conn.close()

        yield request
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        proc.stderr.close()


async def replay(options, rows, blocked=False):
    args = StdioServerParameters(command=ENGINE, args=["mcp", *options], cwd=ROOT)
    with http(options) as api:
        async with stdio_client(args) as (reader, writer):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                assert {tool.name for tool in (await client.list_tools()).tools} == {
                    "skill_search", "skill_route", "skill_load", "skill_section", "skill_doctor"}

                async def call(action, params):
                    result = await client.call_tool("skill_" + action, params)
                    assert not result.isError, result.content
                    return result.structuredContent

                assert api("doctor") == await call("doctor", {})
                api("route", {"agent": "other", "query": "test"}, 400)
                times = [[], []]
                count = 0
                for query, want in rows:
                    payload = {"query": query, "read": True}
                    start = perf_counter()
                    got = api("route", payload)
                    middle = perf_counter()
                    mcp = await call("route", payload)
                    end = perf_counter()
                    times[0].append((middle - start) * 1000)
                    times[1].append((end - middle) * 1000)
                    assert got == mcp, query
                    assert got["retrieval"] == "hybrid"
                    if blocked:
                        assert got["decision"] == "blocked" and "document" not in got
                    elif want:
                        assert got.get("selected") == want, (want, got["decision"], got.get("selected"))
                        doc = got["document"]
                        assert doc["content"].encode() == Path(doc["source"]).read_bytes()
                    else:
                        assert got["decision"] == "none" and "document" not in got
                    if not options and [query, want] in CASES:
                        cli = subprocess.check_output([ENGINE, "route", "-", "--read"],
                                                      input=query.encode(), timeout=20)
                        assert json.loads(cli) == got
                        count += 1
                if not options:
                    for action, params in [("search", {"query": "帮我写一封给客户致歉的邮件"}),
                                           ("load", {"name": "modeldial", "lines": "1:3"})]:
                        assert api(action, params) == await call(action, params)
                print(options or "generic", len(rows), "HTTP=MCP, CLI checks", count,
                      "median ms", [round(median(t), 1) for t in times], flush=True)


async def main():
    await replay([], CASES + REGRESSION)
    await replay(["--agent", "codex"], OLD["implicit/controls"], blocked=True)
    await replay(["--agent", "codex", "--policy", PILOT], OLD["implicit/controls"])


if __name__ == "__main__":
    asyncio.run(main())
