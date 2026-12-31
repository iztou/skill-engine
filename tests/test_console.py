"""Console integration with isolated Skills Manager + shared on-disk workspace."""
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import tomllib
import unittest
from unittest.mock import patch

from skill_engine.cli import parser, execute
from skill_engine.console import create_server, Console
from skill_engine.service import Service
from skill_engine.workspace import Workspace


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = h = Path(tmp.name).resolve()
        env = patch.dict(os.environ, {"HOME": str(h), "CODEX_HOME": str(h / ".codex")})
        env.start()
        self.addCleanup(env.stop)
        self.config = h / ".codex/config.toml"
        self.config.parent.mkdir()
        self.config.write_text('[[skills.config]]\nname = "modeldial"\nenabled = false\n')
        base = h / "skills/modeldial"
        base.mkdir(parents=True)
        (base / "SKILL.md").write_text("private-fixture-markdown")
        db = sqlite3.connect(h / "skills-manager.db")
        db.executescript("""
        CREATE TABLE skills (id,name,description,central_path,enabled,status);
        CREATE TABLE skill_tags (skill_id,tag);
        CREATE TABLE skill_targets (skill_id,tool,target_path,mode,status);
        """)
        db.execute("INSERT INTO skills VALUES ('uid','modeldial','test',?,1,'ok')", (str(base),))
        db.commit()
        db.close()
        self.work = h / "local console"
        self.opts = ["--home", str(h), "--workspace", str(self.work)]
        self.args = parser().parse_args(["console", *self.opts])
        self.server, url = create_server(self.args)
        self.addCleanup(self.server.server_close)
        self.auth = "Bearer " + url.split("#")[1]
        thread = Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def post(self, op, status=200, headers=None, **payload):
        c = HTTPConnection(*self.server.server_address, timeout=4)
        try:
            c.request("POST", "/api/" + op, json.dumps(payload),
                      {"Authorization": self.auth, "Content-Type": "application/json", **(headers or {})})
            r = c.getresponse()
            self.assertEqual(r.status, status)
            return json.loads(r.read())
        finally:
            c.close()

    def test_console_identifies_the_release_that_served_it(self):
        project = Path(__file__).resolve().parents[1] / "pyproject.toml"
        version = tomllib.loads(project.read_text(encoding="utf-8"))["project"]["version"]
        connection = HTTPConnection(*self.server.server_address, timeout=4)
        self.addCleanup(connection.close)
        connection.request("GET", "/")
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        self.assertIn(f"v{version}", response.read().decode())

    def test_only_authorized_local_calls(self):
        self.post("init", 401, {"Authorization": ""})
        self.post("init", 403, {"Origin": "https://example.invalid"})
        self.post("init", 403, {"Host": "example.invalid"})
        self.post("init", 403, {"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(self.post("init")["count"], 1)
        self.post("add", 400, agent="../invalid")
        self.post("debug", 400, agent="generic", query="", read=True)
        self.post("stage", 400, agent="generic", mode="wrong", revision=0)

    def test_batch_is_atomic_and_stale_edits_rejected(self):
        self.post("rules", 400, agent="generic", revision=0,
                  changes={"modeldial": "disabled", "missing": "resident"})
        self.assertEqual(self.post("skills",agent="generic")["revision"], 0)
        self.post("rules", agent="generic", revision=0, changes={"modeldial": "disabled"})
        self.post("toggle", 409, agent="generic", revision=0, enabled=False)
        self.assertEqual(Console(self.args).skills("generic")["items"][0]["mode"], "disabled")
        self.post("rules", agent="generic", revision=1, changes={"modeldial": "inherit"})
        self.assertEqual(self.post("debug", agent="generic", query="modeldial")["decision"], "select")

    def test_shared_policy_effective_without_restart_or_host_writes(self):
        files = [self.config, self.home / "skills-manager.db", self.home / "skills/modeldial/SKILL.md"]
        before = [p.read_bytes() for p in files]
        live = Service(self.home, "codex", workspace=Workspace(self.work), source="http")
        q = dict(query="modeldial", read=True)
        self.assertEqual(live.call("route", q)["reason"], "codex_disabled")
        self.post("rules", agent="codex", revision=0, changes={"modeldial":"on_demand"})
        self.assertIn("document", live.call("route", q))
        self.assertEqual(Service(self.home,"codex").call("route", q)["decision"], "blocked")
        self.post("toggle", agent="codex", revision=1, enabled=False)
        self.assertEqual(live.call("route", q)["reason"], "agent_paused")
        self.assertFalse(live.call("search", {"query":"modeldial"})["matches"])
        with self.assertRaises(PermissionError):
            live.call("load", {"name":"modeldial"})
        self.assertEqual(self.post("debug",agent="generic", **q)["decision"], "select")
        self.assertEqual(self.post("stats",source="http")["total"],3)
        self.assertEqual([p.read_bytes() for p in files], before)

    def test_explicit_deny_has_priority(self):
        policy = self.home / "file.toml"
        policy.write_text('[agents.generic]\nmodeldial = "disabled"')
        self.post("rules", agent="generic",revision=0,changes={"modeldial":"resident"})
        svc = Service(self.home, policy=policy, workspace=Workspace(self.work))
        self.assertEqual(svc.call("route", {"query":"modeldial"})["decision"], "blocked")

    def test_generated_filter_live_and_private(self):
        self.post("add", agent="alpha")
        bundle = self.post("stage", agent="alpha", revision=0)
        client = next(c for c in bundle["clients"] if c["id"] == "alpha")
        path = Path(client["files"][0]["path"])
        self.assertTrue(path.is_relative_to(self.work))
        def run():
            return subprocess.check_output([path], input="modeldial", text=True, cwd=self.home)
        self.assertIn('skill="modeldial"', run())
        self.post("toggle", agent="alpha",revision=1, enabled=False)
        self.assertEqual(run(),"modeldial")
        self.assertEqual(self.post("records",source="hook")["total"],2)
        self.assertFalse((self.config.parent / "hooks.json").exists())

    def test_log_excludes_input_and_document(self):
        self.post("debug",agent="generic",query="PRIVATE-TASK-98541",lexical=True)
        self.assertIn("document",self.post("debug",agent="generic",query="modeldial",read=True))
        payload = self.post("records", source="debug", limit=1, offset=1)
        self.assertEqual(payload["total"],2)
        for secret in (b"PRIVATE-TASK-98541",b"private-fixture-markdown"):
            self.assertNotIn(secret,(self.work / "events.sqlite").read_bytes())

    def test_workspace_opt_in_and_custom_agent(self):
        execute(parser().parse_args(["route","modeldial","--home",str(self.home)]))
        self.assertEqual(self.post("stats")["total"],0)
        execute(parser().parse_args(["route","modeldial","--agent","studio",*self.opts]))
        self.assertIn("studio",[c["id"] for c in self.post("init")["clients"]])
        self.assertEqual(self.post("stats",agent="studio",source="cli")["hits"],1)

    def test_governance_binds_inputs_to_console_and_does_not_block_reads(self):
        from threading import Event
        import time
        for asset in ("governance.js", "governance.css"):
            conn = HTTPConnection(*self.server.server_address, timeout=4)
            try:
                conn.request("GET", "/" + asset)
                res = conn.getresponse()
                self.assertEqual(res.status, 200)
                self.assertTrue(res.read())
            finally:
                conn.close()
        self.post("governance_start", 401, {"Authorization": ""}, online=False)
        self.post("governance_start", 400, online=1)
        self.post("governance_start", 400, online=False, home="/tmp")
        self.post("governance_start", 400, online=True, repo="some/source")
        self.post("governance_status", 400, job="missing")
        gate = Event()
        busy = Event()
        def slow(*args, **kwargs):
            busy.set()
            gate.wait(4)
            raise RuntimeError("do not send me to client")
        def wait(job):
            end = time.monotonic()+4
            while time.monotonic() < end:
                value = self.post("governance_status", job=job)
                if value["state"] != "running":
                    return value
                time.sleep(.02)
            self.fail("job timeout")
        with patch("skill_engine.governance.analysis.analyze", side_effect=slow):
            job = self.post("governance_start", online=False)["job"]
            try:
                self.assertTrue(busy.wait(2))
                self.assertEqual(self.post("governance_status", job=job)["state"], "running")
                self.post("governance_start", 409, online=False)
                self.assertEqual(self.post("init")["count"], 1)
            finally:
                gate.set()
            failed = wait(job)
            self.assertEqual(failed["state"], "failed")
            self.assertNotIn("send me", str(failed))
        before = {p:p.read_bytes() for p in [self.config, self.home/"skills-manager.db", self.work/"events.sqlite"]}
        new = self.post("governance_start", online=False)["job"]
        self.post("governance_status", 400, job=job)
        result = wait(new)
        self.assertEqual(result["state"], "done")
        self.assertEqual(result["report"]["skills"][0]["codex"], "disabled")
        self.assertEqual(before, {p:p.read_bytes() for p in before})
