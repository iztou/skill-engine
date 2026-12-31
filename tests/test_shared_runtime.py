"""Agent-neutral segmented context delivery and shared resident integration."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from skill_engine import local_ipc
from skill_engine.hooks import Context
from skill_engine.http_api import create_server
from skill_engine.resident import Runtime, bound_server
from skill_engine.service import Service
from skill_engine.workspace import Workspace

ROOT = Path(__file__).resolve().parents[1]


class SharedTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        env = patch.dict(os.environ, {"HOME": str(self.home), "CODEX_HOME": str(self.home / ".codex")})
        env.start()
        self.addCleanup(env.stop)
        base = self.home / "skills/modeldial"
        base.mkdir(parents=True)
        self.guide = base / "SKILL.md"
        self.guide.write_text(
            "---\nname: modeldial\n---\n# Seed\n"
            + "固定的测试样本。\n" * 600
            + "## Archive\nprivate fragment\n"
        )
        with closing(sqlite3.connect(self.home / "skills-manager.db")) as db, db:
            db.executescript("""
                CREATE TABLE skills (id,name,description,central_path,enabled,status);
                CREATE TABLE skill_tags(skill_id,tag);
                CREATE TABLE skill_targets(skill_id,tool,target_path,mode,status);
            """)
            db.execute("INSERT INTO skills VALUES ('uid','modeldial','intent',?,1,'ok')", (str(base),))
        self.work = Workspace(self.home / ".console")
        for agent in ("codex", "pi", "kimi", "generic"):
            self.work.register(agent)
        self.svc = self.service()
        self.route = dict(query="modeldial", segmented=True)
        self.api = [sys.executable, "-B", "-m", "skill_engine"]
        self.options = ["--agent", "pi", "--home", str(self.home), "--workspace", str(self.work.root)]

    def service(self, agent="pi", source="http", **kwargs):
        s = Service(self.home, agent, workspace=self.work, source=source, **kwargs)
        s.project = self.home
        return s

    def server(self, server):
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

    def start_resident(self):
        runtime = Runtime(self.service("codex", "desktop"))
        server = self.enterContext(bound_server(local_ipc.endpoint(self.home), runtime))
        self.server(server)
        return runtime

    def invoke(self, args, payload=None):
        return subprocess.check_output(
            [*self.api, *args],
            input=payload,
            cwd=self.home,
            env={**os.environ, "PYTHONPATH": str(ROOT)},
            text=True,
            timeout=10,
        )

    def test_flags_and_profile(self):
        from skill_engine import shared_runtime as rt

        parsers = [ArgumentParser() for _ in range(4)]
        rt.add_flags(*parsers)
        for p in parsers[:3]:
            self.assertTrue(p.parse_args(["--segmented"]).segmented)
        self.assertFalse(rt.host_profile("pi", "hook")["receipts"])
        self.assertTrue(rt.host_profile("codex", "desktop")["receipts"])
        self.assertFalse(rt.host_profile("custom", "hook")["auto_trigger"])
        self.assertTrue(self.svc.call("doctor", {})["host"]["section"])

    def test_segmented_has_no_raw_document(self):
        self.assertNotIn("context", self.svc.call("route", {"query": "modeldial"}))
        reply = self.svc.call("route", self.route)
        self.assertNotIn("document", reply)
        self.assertNotIn(str(self.home), json.dumps(reply))
        self.assertLessEqual(len(reply["context"].encode()), 6000)
        section = reply["section"]
        self.assertGreater(section["count"], 3)
        self.assertTrue(section["initial_parts"])
        ref = section["reference"]
        self.assertIn(ref, reply["context"])
        for part in ("1", "index", "index:2", str(section["count"])):
            got = self.svc.call("section", dict(reference=ref, part=part))
            self.assertEqual(got["bytes"], len(got["content"].encode()))
        self.assertIn("private fragment", got["content"])
        self.assertNotIn("source", got)
        self.guide.write_text("# Short\nOnly a few words.")
        short = self.svc.call("route", self.route)
        self.assertIn("Only a few words.", short["context"])
        self.assertNotIn("section", short)

    def test_recheck_scope_and_policy(self):
        token = self.svc.call("route", self.route)["section"]["reference"]
        read = dict(reference=token, part="2")

        def denied(svc, payload=read):
            with self.assertRaises(PermissionError):
                svc.call("section", payload)

        denied(self.service("kimi"))
        denied(self.svc, dict(read, reference=token[:-1] + ("0" if token[-1] != "0" else "1")))
        wrong = self.service()
        wrong.project = self.home / "skills"
        denied(wrong)
        wrong = self.service()
        wrong.workspace = Workspace(self.home / "other")
        denied(wrong)
        explicit = self.home / "policy.toml"
        explicit.write_text("[agents.pi]\n")
        parent = self.service(policy=explicit)
        other = parent.call("route", self.route)["section"]["reference"]
        denied(self.svc, dict(read, reference=other))
        explicit.write_text('[agents.pi]\nmodeldial="disabled"')
        self.work.change("pi", 0, changes={"modeldial": "on_demand"})
        denied(parent, dict(read, reference=other))
        self.work.change("pi", 1, enabled=False)
        denied(self.svc)
        self.work.change("pi", 2, enabled=True, changes={"modeldial": "resident"})
        denied(self.svc)
        self.work.change("pi", 3, changes={"modeldial": "on_demand"})
        self.assertIn("content", self.svc.call("section", read))
        self.guide.write_text("updated")
        denied(self.svc)

    def test_section_invalid_requests(self):
        for payload in (
            dict(),
            dict(reference="abc", part="1"),
            dict(reference="a" * 64, part="1"),
            dict(reference="a" * 40, part="1"),
            dict(reference="a" * 64, part="1", agent="pi"),
        ):
            with self.assertRaises(ValueError):
                self.svc.call("section", payload)
        for opt in (dict(segmented=1), dict(agent="pi"), dict(segmented="true")):
            with self.assertRaises(ValueError):
                self.svc.call("route", dict(self.route, **opt))

    def test_log_return_is_not_an_injection(self):
        first = self.svc.call("route", self.route)
        ref = first["section"]["reference"]
        size = len(first["context"].encode())
        part = self.svc.call("section", dict(reference=ref, part="3"))
        rows = self.work.events.page(loading="returned")
        self.assertEqual(rows["total"], 1)
        event = rows["items"][0]
        self.assertNotIn("usage", event)
        self.assertEqual(event["delivery"], "returned")
        self.assertEqual(event["returned"]["bytes"], size)
        self.assertEqual(event["returned"]["extra_bytes"], part["bytes"])
        self.assertEqual(event["returned"]["reads"][0]["part"], "3")
        self.assertFalse(self.work.events.page(loading="measured")["items"])
        self.assertFalse(self.work.events.page(loading="unmeasured")["items"])
        stats = self.work.events.stats()
        self.assertGreaterEqual(stats["p50_ms"], 0)
        u = stats["usage"]
        self.assertEqual(
            (u["count"], u["returned_count"], u["returned_bytes"], u["unmeasured"]), (0, 1, size, 0)
        )
        self.assertEqual((u["returned_extra_count"], u["returned_extra_bytes"]), (1, part["bytes"]))
        self.assertIsNone(u["saved_pct"])
        for forbidden in (ref, str(self.home), "private fragment", "固定的测试样本"):
            self.assertNotIn(forbidden.encode(), self.work.events.path.read_bytes())

    def test_http_context_and_section(self):
        srv = create_server(self.svc)
        self.addCleanup(srv.server_close)
        self.server(srv)

        def post(path, body, status=200):
            with closing(HTTPConnection(*srv.server_address, timeout=5)) as c:
                c.request("POST", "/v1/" + path, json.dumps(body), {"Content-Type": "application/json"})
                r = c.getresponse()
                self.assertEqual(r.status, status)
                return json.loads(r.read())

        result = post("route", self.route)
        request = dict(reference=result["section"]["reference"], part="index")
        self.assertIn("Archive", post("section", request)["content"])
        post("section", dict(request, agent="kimi"), 400)
        self.work.change("pi", 0, enabled=False)
        post("section", request, 403)

    def test_cli_and_hook(self):
        for args in (
            ["hook", "--segmented", *self.options],
            ["route", "modeldial", "--segmented", *self.options],
        ):
            result = json.loads(self.invoke(args, json.dumps({"prompt": "modeldial"})))
            ref = result["section"]["reference"]
            self.assertIn(ref, result["context"])
            self.assertIn("Archive", self.invoke(["section", ref, "index", *self.options]))
        ctx = Context(self.svc, mode="guide", allow=("other",), segmented=True)
        self.assertEqual(ctx.lookup("modeldial")["decision"], "blocked")
        self.assertEqual(self.work.events.page()["items"][0]["bytes"], 0)

    def test_shared_server_isolation(self):
        self.start_resident()
        self.work.change("kimi", 0, changes={"modeldial": "disabled"})

        def invoke(target):
            return self.invoke(
                ["hook", "--shared-root", str(self.home), "--segmented", *self.options, "--agent", target],
                json.dumps({"prompt": "modeldial", "agent": "codex"}),
            )

        with ThreadPoolExecutor(max_workers=4) as pool:
            data = list(pool.map(invoke, ["pi", "kimi"] * 2))
        results = [json.loads(s) for s in data]
        self.assertEqual([r["decision"] for r in results], ["select", "blocked"] * 2)
        self.assertNotEqual(results[0]["section"]["reference"], results[2]["section"]["reference"])
        status = local_ipc.health(self.home)
        self.assertEqual(status["requests"], 4)
        self.assertEqual((status["contexts"], status["injected"]), (2, 0))
        self.assertEqual(status["agents"]["pi"]["contexts"], 2)
        self.assertEqual(status["agents"]["kimi"]["contexts"], 0)
        self.assertEqual(status["model"], "lexical")
        self.assertIn("cache", status)
        self.assertEqual(self.work.events.stats(agent="pi")["total"], 2)
        self.assertEqual(self.work.events.stats(agent="kimi")["total"], 2)
        self.assertEqual(self.work.events.stats(agent="codex")["total"], 0)

    def test_shared_must_match_workspace_and_home(self):
        self.start_resident()
        out = self.invoke(
            ["hook", "--shared-root", str(self.home), *self.options, "--workspace", str(self.home / "other")],
            json.dumps({"prompt": "modeldial"}),
        )
        self.assertNotIn("private fragment", out)
        self.assertFalse(local_ipc.health(self.home)["requests"])
        self.assertFalse(self.work.events.stats()["total"])

    def test_shared_bundle_caps_fallback_and_scope(self):
        bundle = self.home / "staging"
        result = json.loads(
            self.invoke(
                [
                    "connect",
                    "pi",
                    "kimi",
                    "--segmented",
                    "--shared-root",
                    str(self.home),
                    "--out",
                    str(bundle),
                    "--capability",
                    "node",
                    "--home",
                    str(self.home),
                ]
            )
        )
        self.assertTrue(all(c["host"]["auto_trigger"] for c in result["clients"]))
        self.assertTrue(all(not c["host"]["receipts"] for c in result["clients"]))
        command = (bundle / "pi-filter").read_text()
        for arg in ("--segmented", "--shared-root", "--capability"):
            self.assertIn(arg, command)

        def run():
            return subprocess.check_output(
                [bundle / "pi-filter"], cwd=self.home, input="modeldial", text=True
            )

        # No resident yet. Only an offline endpoint may try a cold route.
        text = run()
        self.assertTrue(text.startswith("modeldial"))
        self.assertIn("--capability node", text)
        ref = re.search("s1-[a-f0-9]{72}", text)[0]
        self.assertIn(
            "Archive", self.invoke(["section", ref, "index", *self.options, "--capability", "node"])
        )
        with self.assertRaises(PermissionError):
            self.svc.call("section", dict(reference=ref, part="index"))
        self.start_resident()
        self.assertIn("--capability node", run())
        self.assertEqual(self.work.events.stats()["total"], 2)
        state = local_ipc.health(self.home)
        self.assertEqual(state["requests"], 1)
        self.assertEqual(state["agents"]["pi"]["fallbacks"], 1)
        self.assertFalse(state["agents"]["pi"]["fail_open"])

    def test_shared_failed_runtime_and_telemetry(self):
        runtime = self.start_resident()
        args = ["hook", "--shared-root", str(self.home), *self.options, "--format", "filter"]
        with patch.object(Service, "context_route", side_effect=RuntimeError("private detail")):
            self.assertEqual(self.invoke(args, "private test prompt"), "private test prompt")
        local_ipc.report_failure(self.home, "pi", "timeout")
        local_ipc.report_failure(self.home, "codex", "error")
        state = local_ipc.health(self.home)
        self.assertEqual(state["errors"], 1)
        self.assertEqual(state["agents"]["pi"]["errors"], 1)
        self.assertEqual(state["agents"]["pi"]["timeouts"], 1)
        self.assertEqual(state["agents"]["pi"]["fail_open"], 2)
        self.assertEqual(state["agents"]["codex"]["fail_open"], 1)
        self.assertEqual(state["fail_open"], 3)
        self.assertEqual(state["timeouts"], 1)
        self.assertFalse(self.work.events.stats()["total"])
        self.assertNotIn("private", json.dumps(state))
        self.assertEqual(runtime.service.agent, "codex")

    def test_native_desktop_and_shared_delivery_states_do_not_mix(self):
        self.start_resident()
        # A copied executable connects only to the temporary resident.
        entry = self.home / "desktop_entry.py"
        shutil.copy(ROOT / "desktop_entry.py", entry)
        (self.home / "skill_engine").mkdir()
        shutil.copy(ROOT / "skill_engine" / "local_ipc.py", self.home / "skill_engine")
        data = dict(
            prompt="modeldial",
            hook_event_name="UserPromptSubmit",
            transcript_path="never opened",
            cwd=str(self.home),
        )
        env = {**os.environ, "PYTHONPATH": str(ROOT), "CODEX_INTERNAL_ORIGINATOR_OVERRIDE": "Codex Desktop"}

        def submit():
            return subprocess.run(
                [sys.executable, "-B", str(entry)],
                input=json.dumps(data),
                env=env,
                cwd=self.home,
                capture_output=True,
                check=True,
                text=True,
                timeout=6,
            )

        self.assertIn("additionalContext", submit().stdout)
        self.invoke(
            ["hook", "--shared-root", str(self.home), "--segmented", *self.options],
            json.dumps({"prompt": "modeldial"}),
        )
        with patch("skill_engine.resident.route_text", side_effect=ValueError("private text")):
            failed = submit()
        self.assertFalse(failed.stdout)
        self.assertNotIn("private text", failed.stderr)
        status = local_ipc.health(self.home)
        self.assertEqual((status["contexts"], status["injected"], status["fail_open"]), (2, 1, 1))
        self.assertEqual(status["agents"]["codex"]["errors"], 1)
        rows = self.work.events.page()["items"]
        self.assertEqual([r["delivery"] for r in rows], ["returned", "confirmed"])
        self.assertEqual(self.work.events.page(loading="unmeasured")["total"], 0)
        u = self.work.events.stats()["usage"]
        self.assertEqual((u["count"], u["returned_count"], u["unmeasured"]), (1, 1, 0))
        self.assertEqual(u["injected_bytes"], rows[1]["usage"]["injected_bytes"])

    def test_hook_counters_expire_and_never_follow_links(self):
        self.start_resident()
        with patch("skill_engine.local_ipc.time.time", return_value=12345678):
            local_ipc.report_failure(self.home, "pi", "timeout")
            self.assertEqual(local_ipc.health(self.home)["timeouts"], 1)
        self.assertEqual(local_ipc.health(self.home)["timeouts"], 0)
        path = self.work.root / "runtime-metrics.sqlite"
        path.unlink()
        target = self.home / "untouched"
        target.write_text("untouched")
        path.symlink_to(target)
        local_ipc.report_failure(self.home, "pi", "error")
        self.assertEqual(target.read_text(), "untouched")
        self.assertFalse(local_ipc.health(self.home)["fail_open"])

    def test_no_mismatched_or_unregistered_ipc(self):
        runtime = self.start_resident()
        sample = dict(
            v=local_ipc.VERSION,
            op="hook",
            agent="pi",
            home=str(self.home),
            workspace=str(self.work.root),
            cwd=str(self.home),
            prompt="modeldial",
            mode="guide",
            segmented=True,
            allow=[],
            budget=6000,
            capabilities=None,
        )
        for change in (
            dict(agent="unknown"),
            dict(agent="PI"),
            dict(mode="summary"),
            dict(home="/"),
            dict(workspace=str(self.home)),
            dict(policy="extra"),
            dict(cwd="."),
            dict(segmented=1),
            dict(budget=0),
            dict(capabilities=["bad value"]),
            dict(allow="test"),
        ):
            with self.assertRaises((PermissionError, ValueError), msg=change):
                runtime.dispatch(dict(sample, **change))
        self.assertFalse(self.work.events.stats()["total"])

    def test_hot_model_counters(self):
        from skill_engine.semantic import SemanticIndex

        model = SemanticIndex.__new__(SemanticIndex)
        model.cache = None
        model.vectors = {}
        model.hits = model.misses = model.encoded = 0
        model._encode = lambda x: x
        model.np = type("NP", (), dict(stack=list))
        model._refresh(["one", "two"])
        model._refresh(["one", "three"])
        self.assertEqual((model.hits, model.misses), (1, 3))
        model.page_vectors = {}
        self.svc.index = model
        status = Runtime(self.svc).dispatch({"op": "status", "v": local_ipc.VERSION})
        self.assertEqual(status["model"], "hybrid")
        self.assertEqual(status["cache"]["hits"], 1)
        self.assertEqual(status["cache"]["misses"], 3)
        self.assertEqual(status["cache"]["entries"], 2)

    def test_shared_respects_project_and_live_policy(self):
        self.start_resident()
        cmd = ["hook", "--shared-root", str(self.home), "--segmented", *self.options]
        payload = json.dumps(dict(prompt="modeldial", agent="kimi", cwd=str(self.home / "skills")))
        result = json.loads(self.invoke(cmd, payload))
        ref = result["section"]["reference"]
        self.assertIn("Archive", self.invoke(["section", ref, "index", *self.options]))
        blocked = json.loads(self.invoke([*cmd, "--allow", "unrelated"], payload))
        self.assertEqual((blocked["decision"], blocked["context"]), ("blocked", ""))
        self.work.change("pi", 0, enabled=False)
        self.assertEqual(json.loads(self.invoke(cmd, payload))["reason"], "agent_paused")
        with self.assertRaises(PermissionError):
            self.svc.call("section", dict(reference=ref, part="index"))
        self.assertEqual(local_ipc.health(self.home)["agents"]["pi"]["contexts"], 1)

    def test_plain_and_summary_returns_are_separate(self):
        full = self.svc.call("route", dict(query="modeldial", read=True))
        summary = Context(self.svc, mode="summary").lookup("modeldial")
        self.assertTrue(summary["context"])
        records = self.work.events.page(loading="returned")
        self.assertEqual([r["bytes"] for r in records["items"]], [0, full["document"]["bytes"]])
        self.assertEqual([r["returned"]["part_count"] for r in records["items"]], [0, 0])
        u = self.work.events.stats()["usage"]
        self.assertEqual((u["count"], u["unmeasured"], u["returned_count"]), (0, 0, 2))
        self.assertEqual(u["returned_bytes"], len(summary["context"].encode()) + full["document"]["bytes"])

    def test_empty_guides_do_not_count_as_returned(self):
        self.guide.write_text("---\nname: modeldial\n---\n")
        for segmented in (False, True):
            actual = Context(self.svc, segmented=segmented).lookup("modeldial")
            self.assertEqual(
                (actual["decision"], actual["reason"], actual["context"]), ("none", "no_content", "")
            )
        self.assertFalse(self.work.events.stats()["usage"]["returned_count"])

    def test_readonly_metrics_and_limited_budget(self):
        result = Context(self.svc, budget=1536, segmented=True).lookup("modeldial")
        self.assertLessEqual(len(result["context"].encode()), 1536)
        self.assertIn(result["section"]["reference"], result["context"])
        with self.assertRaises(ValueError):
            Context(self.svc, budget=800, segmented=True)
        with patch("skill_engine.usage.return_read", side_effect=sqlite3.OperationalError("offline")):
            part = self.svc.call("section", dict(reference=result["section"]["reference"], part="index"))
        self.assertIn("Archive", part["content"])
        self.assertEqual(self.work.events.stats()["usage"]["returned_extra_count"], 0)


class SharedSourceTests(unittest.TestCase):
    from test_variants import VariantTests as _fixture

    setUp = _fixture.setUp
    post = _fixture.post
    fixture = _fixture.fixture

    def test_dynamic_sections_do_not_switch_sources(self):
        self.fixture()
        for path in self.paths:
            file = path / "SKILL.md"
            file.write_text(
                file.read_text() + "\n" + "Extra instructions.\n" * 600 + "## Final\n" + path.name
            )
        scan = self.post("discover", agent="codex")
        payload = dict(
            agent="codex",
            revision=scan["revision"],
            priority=0,
            dynamic=True,
            ids=[i["id"] for i in scan["items"] if i["name"] == "openbot-export"],
        )
        preview = self.post("import_preview", **payload)
        self.post("import_save", **payload, token=preview["token"])
        self.live.source = "http"

        def select(name):
            return self.live.call("route", dict(query=f"把 {name} 的助手导入到 OpenBot", segmented=True))

        args = [
            dict(reference=section["reference"], part=str(section["count"]))
            for section in (select(name)["section"] for name in ("Grok Bot", "Hermes Agent"))
        ]
        for n in range(2):
            self.assertIn(self.paths[n].name, self.live.call("section", args[n])["content"])
        (self.paths[0] / "SKILL.md").write_text("# Replaced")
        with self.assertRaises(PermissionError):
            self.live.call("section", args[0])
        self.assertEqual(select("Grok Bot")["decision"], "blocked")
        self.assertIn(self.paths[1].name, self.live.call("section", args[1])["content"])
