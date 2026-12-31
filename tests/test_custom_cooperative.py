"""A standalone host, real loopback v2 HTTP and a private synthetic catalog."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
import re
from socket import socket
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

from examples.custom_agent.cooperative import Agent
from skill_engine.http_api import create_server
from skill_engine.negotiation import Gateway
from test_cooperation import host, library

QUESTION = "Select coating-check or foil-check."
TOKEN = "test-local-token"


def user(text=QUESTION):
    return {"role": "user", "content": text}


def references(text):
    return re.findall(r"skill_choose (c2-[0-9a-f]{48}) ", text)


class CustomHost(TestCase):
    def setUp(self):
        self.service = host(self)
        self.service.source = "http"
        self.service.project = self.service.home
        self.api = Gateway(self.service)
        self.calls = []

        def dispatch(action, data):
            self.calls.append((action, data))
            return Gateway.call(self.api, action, data)

        self.api.call = dispatch
        with patch.dict(os.environ, SKILL_ENGINE_TOKEN=TOKEN):
            server = self.enterContext(create_server(self.service, gateway=self.api))
            self.agent = Agent(server.server_port, "sample")
        thread = Thread(target=server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

    def register(self, choose, decline, sample):
        self.tools = {"skill_choose": choose, "skill_decline": decline}
        self.sample = sample
        return self.tools["skill_choose"](sample, "start") == "ready"

    def test_health_or_tool_claim_is_not_proof(self):
        def failed(choose, decline, sample):
            choose(sample)
            raise RuntimeError("private callback message")

        self.assertTrue(self.agent.alive())
        self.assertEqual(self.calls, [])
        for trial in (None, "unknown", lambda *_: True, failed):
            with self.agent.turn(user(), trial) as text:
                self.assertEqual(text, "")
            self.assertEqual(self.calls[-1], ("offer", {"query": QUESTION}))
        library(self.service.home, **{"email-drafter": "MAIL ONLY"})
        with self.agent.turn(user(QUESTION + " Also write a customer email.")) as text:
            self.assertIn("MAIL ONLY", text)
            self.assertNotIn("c2-", text)
            self.assertNotIn("PRIVATE BODY", text)

    def test_trial_read_selection_and_turn_lifetime(self):
        with self.agent.turn(user(), self.register) as text:
            self.assertEqual([op for op, _ in self.calls], ["probe", "choose", "offer"])
            self.assertRegex(self.sample, r"^p2-[0-9a-f]{48}$")
            self.assertRegex(self.calls[-1][1]["proof"], r"^q2-[0-9a-f]{48}$")
            self.assertNotRegex(text, r"PRIVATE BODY|p2-|q2-|/private/")
            a, b = references(text)
            choose = self.tools["skill_choose"]
            for ref, part in ((self.sample, "start"), ("foil-check", "start"), ([], "1"),
                              ("c2-" + "0"*48, "start"), (a, "0"), (a, "index"), (a, None)):
                self.assertEqual(choose(ref, part), "")
            self.assertEqual(len(self.calls), 3)
            self.assertIn("PRIVATE BODY", choose(a))
            self.assertFalse(choose(b))
            self.assertFalse(choose(a))
            self.assertFalse(self.tools["skill_decline"](a))
        count = len(self.calls)
        self.assertFalse(choose(a, "index"))
        self.assertEqual(len(self.calls), count)
        with self.agent.turn(user(), self.register) as fresh:
            first, other = references(fresh)
            self.assertFalse(self.tools["skill_choose"](a, "index"))
            self.assertTrue(self.tools["skill_decline"](first))
            self.assertFalse(self.tools["skill_choose"](other))
        self.assertEqual(self.service.workspace.events.stats()["cooperation"]["declined"], 2)

    def test_followup_budget_is_shared_across_tasks_and_threads(self):
        pages = "".join(f"## Step {i}\n" + "测试材料" * 135 + f"\nEND {i}\n" for i in range(12))
        library(self.service.home, **{"foil-check": pages, "coating-check": pages})
        with self.agent.turn(user("Use foil-check and separately use coating-check."), self.register) as text:
            self.assertLessEqual(len(text.encode()), 6000)
            refs = references(text)
            self.assertEqual(len(refs), 2)
            choose = self.tools["skill_choose"]
            index = choose(refs[0], "index")
            self.assertIn("Step 11", index)
            with ThreadPoolExecutor(max_workers=3) as pool:
                bodies = list(pool.map(lambda n: choose(refs[n % 2], str(n)), range(2, 13)))
            total = len(index.encode()) + sum(len(s.encode()) for s in bodies)
            self.assertGreater(total, 9000)
            self.assertLessEqual(total, 12000)
            self.assertIn("", bodies)
        stats = self.service.workspace.events.stats()["cooperation"]
        self.assertEqual((stats["extra_bytes"], stats["verified_bytes"]), (total, 0))

    def test_expiry_bad_identity_transport_and_invalid_events_fail_open(self):
        log = StringIO()
        with redirect_stdout(log), redirect_stderr(log):
            for message in (None, dict(role="tool", content="foil-check"), user("\ud800"),
                            user("<skill-engine-context already"), user("x" * 8193)):
                with self.agent.turn(message, self.register) as text:
                    self.assertFalse(text)
            self.assertFalse(self.calls)
            with socket() as offline:
                offline.bind(("127.0.0.1", 0))
                for agent in (Agent(offline.getsockname()[1], "sample", timeout=.2),
                              Agent(self.agent.port, "other", token=TOKEN),
                              Agent(self.agent.port, "sample", token="wrong")):
                    with agent.turn(user("foil-check"), self.register) as text:
                        self.assertFalse(text)
            with self.agent.turn(user(), self.register) as text:
                ref, _ = references(text)
                with patch("time.time", return_value=10**11):
                    self.assertFalse(self.tools["skill_choose"](ref))
        self.assertEqual(log.getvalue(), "")
        self.assertNotIn(TOKEN, repr(self.agent))

    def test_wrong_task_or_oversized_context_is_discarded(self):
        call = self.api.call
        for fault in ("task", "size", "id", "proof", "scope"):
            def changed(action, data):
                reply = call(action, data)
                if action == "choose" and reply.get("status") == "returned":
                    reply["task"] = "t9"
                if action == "offer" and fault == "size":
                    reply["context"] = reply["context"] * 20
                    reply["bytes"] = len(reply["context"].encode())
                if action == "offer" and fault == "id":
                    reply["groups"][0]["id"] = "other"
                if action == "offer" and fault in ("proof", "scope"):
                    ref = references(reply["context"])[0]
                    new = data["proof"] if fault == "proof" else "c2-" + "0"*48
                    reply["context"] = reply["context"].replace(ref, new)
                return reply

            self.api.call = changed
            with self.agent.turn(user(), self.register) as text:
                if fault == "task":
                    self.assertFalse(self.tools["skill_choose"](references(text)[0]))
                else:
                    self.assertFalse(text)
