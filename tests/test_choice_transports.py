"""Loopback HTTP and real MCP stdio with a private synthetic catalog."""

from http.client import HTTPConnection
from importlib.util import find_spec
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryFile
from threading import Thread
import unittest
from unittest.mock import patch

import test_cooperation as demo
from skill_engine.http_api import create_server


ROOT = Path(__file__).resolve().parents[1]
QUERY = demo.Selection.question
PROBE = r"^p2-[0-9a-f]{48}$"
PROOF = r"^q2-[0-9a-f]{48}$"
CHOICE = r"^c2-[0-9a-f]{48}$"
MARKER = "PRIVATE-TRANSPORT-VALUE"
FIELDS = dict(probe=set(), offer={"query", "proof"}, choose={"reference", "part"}, decline={"reference"})


class Transport:
    def setUp(self):
        self.service = demo.host(self)
        home = self.service.home
        self.enterContext(patch.dict(os.environ, HOME=str(home), CODEX_HOME=str(home / ".codex")))
        os.environ.pop("SKILL_ENGINE_TOKEN", None)

    def assert_dormant(self, response):
        self.assertFalse(response["context"])
        self.assertFalse(any(g["candidates"] for g in response["groups"]))

    def choices(self, response):
        self.assertEqual(response["decision"], "ambiguous")
        group, = response["groups"]
        options = group["candidates"]
        self.assertEqual({item["skill"] for item in options}, {"coating-check", "foil-check"})
        for item in options:
            self.assertRegex(item["reference"], CHOICE)
        self.assertFalse("PRIVATE BODY" in json.dumps(response))
        return [item["reference"] for item in options]

    def assert_anonymous(self, value):
        for marker in (MARKER, str(self.service.home), QUERY, "PRIVATE BODY"):
            self.assertFalse(marker in value)


class HttpTransport(Transport, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.service.source = "http"

    def test_adapter_errors_do_not_forward_private_gateway_messages(self):
        class ClosedGateway:
            chooser_only = False

            @staticmethod
            def call(action, params):
                raise PermissionError(MARKER)

        server = create_server(self.service, gateway=ClosedGateway())
        self.listen(server)
        self.request(server.server_port, "/v2/choose", 403, {"reference": "c2-" + "a" * 48})

    def start(self, *, legacy=False, only=False):
        if legacy:
            server = create_server(self.service)
        else:
            from skill_engine.negotiation import Gateway

            gateway = Gateway(self.service, chooser_only=only)
            server = create_server(self.service, gateway=gateway)
        return self.listen(server)

    def listen(self, server):
        self.assertEqual(server.server_address[0], "127.0.0.1")
        worker = Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(server.shutdown)
        return server.server_port

    def request(self, port, path, status=200, data=None, headers=None):
        conn = HTTPConnection("127.0.0.1", port, timeout=4)
        body = None if data is None else json.dumps(data).encode()
        try:
            conn.request("GET" if body is None else "POST", path, body,
                         {"Content-Type": "application/json", **(headers or {})})
            response = conn.getresponse()
            self.assertEqual(response.status, status, path)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            reply = json.loads(response.read())
            if status >= 400:
                self.assert_anonymous(json.dumps(reply))
            return reply
        finally:
            conn.close()

    def authorize(self, port):
        probe = self.request(port, "/v2/probe", data={})
        self.assertRegex(probe["reference"], PROBE)
        ready = self.request(port, "/v2/choose", data={"reference": probe["reference"]})
        self.assertEqual(ready["status"], "ready")
        self.assertRegex(ready["proof"], PROOF)
        return ready["proof"]

    def ask(self, port):
        proof = self.authorize(port)
        return self.choices(self.request(port, "/v2/offer", data=dict(query=QUERY, proof=proof)))

    def test_default_surface_and_negotiated_surface_do_not_mix(self):
        old = self.start(legacy=True)
        new = self.start()
        narrow = self.start(only=True)
        self.assertEqual(self.request(old, "/health")["schema"], 1)
        for port in (new, narrow):
            self.assertEqual(self.request(port, "/health")["status"], "ok")
            self.request(port, "/v1/doctor", 404)
            self.request(port, "/v1/search", 404, dict(query=QUERY))
            self.request(port, "/v1/load", 404, dict(name="foil-check"))
        for action in FIELDS:
            self.request(old, "/v2/" + action, 404, {})
        for action in ("probe", "offer"):
            self.request(narrow, "/v2/" + action, 404, {})
        self.request(new, "/v2/offer", 405)
        self.request(new, "/v2/probe", 403, {}, {"Origin": "https://example.invalid"})
        self.assertEqual(self.request(old, "/v1/doctor")["skills"], 3)
        self.assertIn("document", self.request(old, "/v1/load", data=dict(name="foil-check")))

    def test_explicit_probe_and_real_choice_through_a_restricted_reader(self):
        port = self.start()
        reader = self.start(only=True)
        self.assert_dormant(self.request(port, "/v2/offer", data=dict(query=QUERY)))
        probe = self.request(port, "/v2/probe", data={})
        self.request(reader, "/v2/choose", 400, {"reference": probe["reference"]})
        a, b = self.ask(port)
        chosen = self.request(reader, "/v2/choose", data=dict(reference=a, part="start"))
        self.assertIn("PRIVATE BODY", chosen["context"])
        self.assertTrue(chosen["parts"])
        duplicate = self.request(port, "/v2/choose", data=dict(reference=a))
        self.assertEqual((duplicate["status"], duplicate["context"]), ("duplicate", ""))
        self.request(port, "/v2/choose", 403, dict(reference=b))
        a, b = self.ask(port)
        self.assertEqual(self.request(reader, "/v2/decline", data=dict(reference=a))["status"], "declined")
        self.request(port, "/v2/choose", 403, dict(reference=b))

    def test_probe_is_single_use_and_proof_expires_after_reuse_in_scope(self):
        port = self.start()
        probe = self.request(port, "/v2/probe", data={})
        params = dict(reference=probe["reference"])
        ready = self.request(port, "/v2/choose", data=params)
        self.request(port, "/v2/choose", 403, params)
        args = dict(query=QUERY, proof=ready["proof"])
        for _ in range(2):
            self.choices(self.request(port, "/v2/offer", data=args))
        with patch("time.time", return_value=10**11):
            self.request(port, "/v2/offer", 403, args)

    def test_expiry_and_illegal_fields_do_not_disclose_arguments(self):
        port = self.start()
        a, _ = self.ask(port)
        for path, args in (
            ("probe", dict(query=MARKER)), ("offer", dict(query=QUERY, can_choose=True)),
            ("offer", dict(query=QUERY, agent=MARKER)), ("offer", dict(query=QUERY, allow=[])),
            ("offer", dict(query=QUERY, proof="")), ("offer", dict(query=QUERY, proof=MARKER)),
            ("choose", dict(reference=a, part="0")), ("choose", dict(reference=a, name=MARKER)),
            ("decline", dict(reference=a, part="start")),
        ):
            self.request(port, "/v2/" + path, 400, args)
        self.request(port, "/v2/offer", 403, dict(query=QUERY, proof="q2-" + "a" * 48))
        with patch("time.time", return_value=10**11):
            self.request(port, "/v2/choose", 403, dict(reference=a))

    def test_bearer_and_local_client_rules_still_apply(self):
        with patch.dict(os.environ, SKILL_ENGINE_TOKEN="synthetic-token"):
            port = self.start()
        self.request(port, "/v2/probe", 401, {})
        auth = {"Authorization": "Bearer synthetic-token"}
        self.request(port, "/v2/probe", 403, {}, {**auth, "Sec-Fetch-Site": "same-origin"})
        self.assertRegex(self.request(port, "/v2/probe", 200, {}, auth)["reference"], PROBE)


@unittest.skipUnless(find_spec("mcp"), "optional MCP SDK not installed")
class MCPTransport(Transport, unittest.TestCase):
    def test_cooperative_stdio(self):
        import anyio

        anyio.run(self.exercise, False)

    def test_reader_only_stdio(self):
        import anyio

        anyio.run(self.exercise, True)

    async def exercise(self, only):
        import anyio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        home, workspace = self.service.home, self.service.workspace.root
        args = ["-B", "-m", "skill_engine", "mcp", "--cooperative",
                "--home", str(home), "--workspace", str(workspace), "--agent", "generic"]
        if only:
            args += ["--chooser-only"]
        params = StdioServerParameters(
            command=sys.executable, args=args, cwd=ROOT,
            env={"HOME": str(home), "CODEX_HOME": str(home / ".codex")},
        )
        with anyio.fail_after(30), TemporaryFile(mode="w+") as log:
            async with stdio_client(params, errlog=log) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    self.assertEqual((await session.initialize()).serverInfo.name, "skill-engine")
                    visible = {"choose", "decline"} if only else set(FIELDS)
                    tools = (await session.list_tools()).tools
                    self.assertEqual({t.name for t in tools}, {"skill_" + a for a in visible})
                    for t in tools:
                        self.assertFalse(t.inputSchema["additionalProperties"])
                        self.assertEqual(set(t.inputSchema["properties"]), FIELDS[t.name[6:]])
                        if t.name == "skill_choose":
                            pattern = t.inputSchema["properties"]["reference"]["pattern"]
                            self.assertRegex("c2-" + "1" * 48, pattern)
                            if only:
                                self.assertNotRegex("p2-" + "2" * 48, pattern)
                            else:
                                self.assertRegex("p2-" + "2" * 48, pattern)
                    await self.calls(session, only)
            log.seek(0)
            self.assert_anonymous(log.read())

    async def calls(self, session, only):
        async def invoke(action, invalid=False, **params):
            result = await session.call_tool("skill_" + action, params)
            self.assertEqual(result.isError, invalid, action)
            if invalid:
                self.assert_anonymous(result.content[0].text)
                return None
            self.assertTrue(json.loads(result.content[0].text) == result.structuredContent)
            return result.structuredContent

        for name in ("load", "search", "doctor", "section", "route"):
            await invoke(name, True)
        await invoke("choose", True, reference=MARKER)
        await invoke("decline", True, reference="c2-" + "0" * 48, name=MARKER)
        if only:
            await invoke("probe", True)
            await invoke("offer", True, query=MARKER)
            # Simulate the in-process routing half of the same host. The reader
            # subprocess may redeem references but cannot create a new offer.
            from skill_engine.negotiation import Gateway
            from skill_engine.service import Service

            host = Service(self.service.home, "generic", workspace=self.service.workspace, source="mcp")
            host.project = ROOT
            gateway = Gateway(host)
            probe = gateway.call("probe", {})
            await invoke("choose", True, reference=probe["reference"])
            ready = gateway.call("choose", {"reference": probe["reference"]})
            args = dict(query=QUERY, proof=ready["proof"])
            ref, _ = self.choices(gateway.call("offer", args))
            self.assertIn("PRIVATE BODY", (await invoke("choose", reference=ref))["context"])
            ref, _ = self.choices(gateway.call("offer", args))
            self.assertEqual((await invoke("decline", reference=ref))["status"], "declined")
            return
        await invoke("probe", True, query=MARKER)
        await invoke("offer", True, query=QUERY, proof=MARKER)
        self.assert_dormant(await invoke("offer", query=QUERY))

        async def ask():
            token = (await invoke("probe"))["reference"]
            self.assertRegex(token, PROBE)
            answer = await invoke("choose", reference=token)
            self.assertEqual(answer["status"], "ready")
            self.assertRegex(answer["proof"], PROOF)
            return self.choices(await invoke("offer", query=QUERY, proof=answer["proof"]))

        first, other = await ask()
        await invoke("choose", True, reference=first, part="0")
        selected = await invoke("choose", reference=first, part="start")
        self.assertIn("PRIVATE BODY", selected["context"])
        self.assertTrue(selected["parts"])
        await invoke("choose", True, reference=other)
        first, other = await ask()
        self.assertEqual((await invoke("decline", reference=first))["status"], "declined")
        await invoke("choose", True, reference=other)
