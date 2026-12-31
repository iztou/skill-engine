"""Exercise the cooperative CLI gateway against an isolated lexical catalog and local SSE sink."""
from contextlib import closing
from copy import deepcopy
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
from select import select
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest import TestCase

from skill_engine.hooks import Context, MARK
from skill_engine.service import Service
from skill_engine.workspace import Workspace
from test_cooperation import library
from test_proxy import END, ENV, FIRST, LOCAL, Provider

ROOT = Path(__file__).resolve().parents[1]
RESPONSES, CHAT, MESSAGES = "/v1/responses", "/v1/chat/completions", "/v1/messages"
PATHS = (RESPONSES, CHAT, MESSAGES)
UNCERTAIN = "Select coating-check or foil-check."
MIXED = UNCERTAIN + " Also write a customer email."
ANSWER = '[{"questionItemId":"1","answer":"foil-check"}]'
QUESTION = f"<send_user_message_question_reply>{ANSWER}</send_user_message_question_reply>"


def request(path, prompt):
    data = dict(model="loopback", stream=True)
    if path == RESPONSES:
        return dict(data, instructions="Keep the instructions.", input=prompt)
    messages = [{"role": "user", "content": "prior"}, {"role": "assistant", "content": "done"}]
    if path == CHAT:
        messages.insert(0, {"role": "system", "content": "Keep the instructions."})
    else:
        data.update(system="Keep the instructions.", max_tokens=32)
    messages.append({"role": "user", "content": [{"type": "text", "text": prompt}]})
    return dict(data, messages=messages)


class ChoiceProxy(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.home = library(self.root / "home", **{
            "coating-check": "COATING PRIVATE BODY", "foil-check": "FOIL PRIVATE BODY",
            "email-drafter": "MAIL PRIVATE BODY",
        })
        self.workspace = Workspace(self.root / "work")

    def start(self, *options):
        upstream = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), Provider))
        upstream.calls, upstream.gate = [], Event()
        upstream.gate.set()
        thread = Thread(target=upstream.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(upstream.shutdown)
        self.calls = upstream.calls
        # The checkout's engine wrapper adds a semantic model. Use the same CLI without it.
        command = [sys.executable, "-B", "-s", "-P", "-m", "skill_engine", "proxy",
                   "--cooperative", "--agent", "generic", "--home", self.home,
                   "--workspace", self.workspace.root, "--upstream",
                   f"http://127.0.0.1:{upstream.server_port}", *options]
        env = dict(ENV, HOME=str(self.root), PYTHONPATH=str(ROOT))
        proc = self.enterContext(subprocess.Popen(command, cwd=self.root, env=env,
                                                 stderr=subprocess.PIPE, text=True))
        self.addCleanup(proc.terminate)
        self.assertTrue(select([proc.stderr], [], [], 10)[0], "proxy startup timed out")
        line = proc.stderr.readline()
        match = re.search(r"127[.]0[.]0[.]1:([0-9]+)", line)
        if not match:
            proc.wait(timeout=5)
            self.fail(line + proc.stderr.read())
        self.port = int(match[1])

    def post(self, path, body):
        headers = {"Content-Type": "application/json"}
        if path == MESSAGES:
            headers["x-api-key"] = LOCAL
        else:
            headers["Authorization"] = "Bearer " + LOCAL
        with closing(HTTPConnection("127.0.0.1", self.port, timeout=10)) as conn:
            conn.request("POST", path, json.dumps(body).encode(), headers)
            with conn.getresponse() as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.read(), FIRST + END)
        (actual_path, _, sent), = self.calls
        self.calls.clear()
        self.assertEqual(actual_path, path)
        return sent

    def test_only_independent_target_is_delivered_once(self):
        self.start("--mode", "guide")
        for path in PATHS:
            with self.subTest(path=path):
                original = request(path, MIXED)
                sent = self.post(path, original)
                restored = deepcopy(sent)
                if path == RESPONSES:
                    restored["input"], _, extra = restored["input"].partition("\n\n")
                else:
                    block = restored["messages"][-1]["content"].pop()
                    self.assertEqual(block["type"], "text")
                    extra = block["text"]
                self.assertEqual(restored, original)
                self.assertEqual(extra.count(MARK), 1)
                self.assertIn("MAIL PRIVATE BODY", extra)
                self.assertEqual(extra.count("PRIVATE BODY"), 1)
                for hidden in ("foil-check", "coating-check", "skill_choose", "c2-", "/private/"):
                    self.assertNotIn(hidden, extra)
                self.assertEqual(self.post(path, sent), sent)
        stats = self.workspace.events.stats()["cooperation"]
        self.assertEqual((stats["requests"], stats["tasks"], stats["selected"]), (3, 6, 3))
        self.assertEqual(stats["verified_bytes"], 0)

    def test_default_is_summary_and_catalog_outage_is_transparent(self):
        self.start()
        original = request(RESPONSES, "Use coating-check and separately use foil-check.")
        sent = self.post(RESPONSES, original)
        self.assertIn("Purpose of coating-check", sent["input"])
        self.assertIn("Purpose of foil-check", sent["input"])
        for hidden in ("PRIVATE BODY", "/private/", "skill_choose", "c2-"):
            self.assertNotIn(hidden, sent["input"])
        offline = self.home.rename(self.root / "offline")
        self.assertEqual(self.post(RESPONSES, original), original)
        offline.rename(self.home)
        self.assertEqual(self.post(RESPONSES, original), sent)

    def test_questionnaires_and_tool_outputs_do_not_route(self):
        self.start("--mode", "guide")
        tools = {
            RESPONSES: {"type": "function_call_output", "call_id": "c", "output": "foil-check"},
            CHAT: {"role": "tool", "tool_call_id": "c", "content": "foil-check"},
            MESSAGES: {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c",
                                                    "content": "foil-check"}]},
        }
        for path in PATHS:
            with self.subTest(path=path):
                for prompt in (QUESTION, ANSWER):
                    original = request(path, prompt)
                    self.assertEqual(self.post(path, original), original)
                body = request(path, "foil-check")
                if path == RESPONSES:
                    body["input"] = [{"role": "user", "content": "foil-check"}, tools[path]]
                else:
                    body["messages"].append(tools[path])
                self.assertEqual(self.post(path, body), body)
        self.assertEqual(self.workspace.events.page()["total"], 0)
        for path in PATHS:
            for prompt in (UNCERTAIN, "把明天见翻译成英文，只给译文。"):
                original = request(path, prompt)
                self.assertEqual(self.post(path, original), original)

    def test_explicit_context_handles_responses_blocks_and_existing_context(self):
        self.workspace.register("generic")
        service = Service(self.home, "generic", workspace=self.workspace, source="proxy")
        context = Context(service, cooperative=True, mode="guide")
        pages = "".join(f"## Step {i}\n" + "FOIL PRIVATE BODY\n" * 65 for i in range(10))
        library(self.home, **{"foil-check": pages})
        blocks = [{"type": "input_text", "text": "foil-check"}]
        body = {"input": [{"role": "user", "content": blocks}],
                "tools": [{"type": "function", "name": "keep"}]}
        sent = context.transform(RESPONSES, body)
        self.assertEqual(sent["tools"], body["tools"])
        self.assertEqual(sent["input"][0]["content"][:-1], blocks)
        extra = sent["input"][0]["content"][-1]
        self.assertEqual(extra["type"], "input_text")
        self.assertIn("FOIL PRIVATE BODY", extra["text"])
        self.assertLessEqual(len(extra["text"].encode()), context.budget)
        self.assertNotIn("skill_choose", extra["text"])
        self.assertNotIn("c2-", extra["text"])
        supplied = dict(body, instructions=extra["text"])
        self.assertIs(context.transform(RESPONSES, supplied), supplied)
        self.assertEqual(self.workspace.events.page()["total"], 1)
