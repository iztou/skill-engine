"""Public adapter checks. Running this file directly also runs the transport suites."""

import argparse
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
import secrets
import select
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from examples.custom_agent.adapter import Agent, detect_capabilities
from skill_engine.workspace import Workspace


def isolated(home):
    return dict(
        HOME=str(home),
        CODEX_HOME=str(home / ".codex"),
        PYTHONDONTWRITEBYTECODE="1",
        PATH=os.pathsep.join((str(Path(sys.executable).parent), "/usr/bin", "/bin")),
    )


class Contract(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.env = dict(isolated(self.root), SKILL_ENGINE_TOKEN=secrets.token_hex(16))
        self.enterContext(patch.dict(os.environ, self.env, clear=True))
        self.home = self.root / "sample"
        self.app = self.home / "skill-engine.pyz"
        self.run_app([ROOT / "skill-engine.py", "install", "--home", self.home])
        self.work = Workspace(self.home / "workspace")
        self.guide = self.home / "skills/modeldial/SKILL.md"
        self.guide.parent.mkdir()
        self.guide.write_text(
            "---\nname: modeldial\n---\n# Demo\n" + "这是来自测试目录的示例。\n" * 460 + "## Last\n末段校验"
        )
        self.message = {"role": "user", "content": "查模型排名"}

    def run_app(self, args, stdin=""):
        proc = subprocess.run(
            [sys.executable, "-B", *args],
            input=stdin,
            text=True,
            env=self.env,
            cwd=self.root,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def start(self):
        proc = self.enterContext(
            subprocess.Popen(
                [sys.executable, "-I", "-B", self.app, "http", "--agent", "sample"],
                cwd=self.root,
                env=self.env,
                stderr=subprocess.PIPE,
                text=True,
            )
        )
        self.addCleanup(proc.terminate)
        self.assertTrue(select.select([proc.stderr], [], [], 10)[0])
        banner = re.fullmatch(
            r"Skill Engine HTTP http://127[.]0[.]0[.]1:(\d+) \(Bearer\)", proc.stderr.readline().strip()
        )
        self.assertIsNotNone(banner)
        self.port = int(banner[1])
        return Agent(self.port, "sample", capabilities=())

    def test_probe_identity_and_fail_open_without_sending_the_task(self):
        client = self.start()
        info = client.probe()
        self.assertTrue(info["available"])
        self.assertEqual(info["host"], dict(section=True, auto_trigger=False, inject=False, receipts=False))
        self.assertNotIn(self.env["SKILL_ENGINE_TOKEN"], repr(client) + json.dumps(info))
        for too_early in (Agent(self.port, "other"), Agent(self.port, "sample", token="wrong")):
            self.assertFalse(too_early.before_message(self.message).context)
        for message in (
            dict(role="tool", content="modeldial"),
            dict(role="user", content="<skill-engine-context already"),
            dict(role="user", content="a" * 8193),
        ):
            self.assertFalse(client.before_message(message).context)
        self.assertEqual(self.work.events.page()["total"], 0)

    def test_unavailable_endpoint_and_invalid_host_events_do_not_interrupt_the_turn(self):
        with socket.socket() as offline:
            offline.bind(("127.0.0.1", 0))
            client = Agent(offline.getsockname()[1], "sample", timeout=0.2)
            self.assertFalse(client.probe()["available"])
            self.assertFalse(client.before_message(self.message).context)
        client = self.start()
        for invalid in (None, dict(role="user", content="\ud800")):
            self.assertFalse(client.before_message(invalid).context)
        self.assertEqual(self.work.events.page()["total"], 0)

    def test_new_adapter_uses_real_http_and_rechecks_each_part(self):
        agent = self.start()
        guide = agent.before_message(self.message)
        self.assertGreater(guide.count, 2)
        self.assertLessEqual(len(guide.context.encode()), 6000)
        self.assertIn("末段校验", guide.read_part(str(guide.count)))
        self.assertFalse(guide.read_part("0"))
        (event,) = self.work.events.page()["items"]
        self.assertEqual(event["delivery"], "returned")
        self.assertEqual(event["returned"]["extra_count"], 1)
        self.work.change("sample", 0, changes={"modeldial": "disabled"})
        self.assertFalse(guide.read_part("1"))
        self.assertFalse(agent.before_message(self.message).context)
        self.work.change("sample", 1, changes={"modeldial": "inherit"})
        self.guide.write_text("# Changed\nA new guide")
        self.assertFalse(guide.read_part("index"))
        fresh = agent.before_message(self.message)
        self.assertIn("A new guide", fresh.context)
        self.assertIsNone(fresh.read_part)

    def test_new_adapter_console_example_and_capability_detection(self):
        self.start()
        demo = ROOT / "examples/custom_agent/adapter.py"
        args = [demo, "--port", str(self.port), "--agent", "sample"]
        report = self.run_app([*args, "--probe", "--capability", "custom-tool"])
        self.assertEqual(report["capabilities"], ["custom-tool"])
        result = self.run_app([*args, "--part", "index"], self.message["content"])
        self.assertIn("Last", result["part"])
        self.assertIn("modeldial", result["context"])
        (self.root / "pandoc").write_text('#!/bin/sh\nprintf executed > "$HOME/ran"\n')
        (self.root / "pandoc").chmod(0o700)
        with patch.dict(os.environ, PATH=str(self.root)):
            self.assertIn("pandoc", detect_capabilities())
        self.assertFalse((self.root / "ran").exists())

    def test_connect_and_cli_hook_share_the_installation_but_have_distinct_profiles(self):
        proposed = self.run_app([self.app, "connect", "sample"])
        self.assertEqual((proposed["preview"], proposed["registered"]), (True, False))
        self.assertEqual(
            proposed["clients"][0]["host"],
            dict(section=True, auto_trigger=False, inject=True, receipts=False),
        )
        args = ["--agent", "sample", "--segmented", "--capability", "custom-tool"]
        decision = self.run_app([self.app, "route", "-", *args], self.message["content"])
        hook = self.run_app(
            [self.app, "hook", *args],
            json.dumps(dict(event="before_agent_start", prompt=self.message["content"])),
        )
        self.assertEqual((decision["selected"], hook["skill"]), ("modeldial", "modeldial"))
        self.assertEqual(decision["section"]["count"], hook["section"]["count"])
        self.assertNotEqual(decision["section"]["reference"], hook["section"]["reference"])
        self.assertFalse((self.root / ".skills-manager").exists())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-mcp", action="store_true", help="fail if the optional SDK is missing")
    if parser.parse_args().require_mcp and not find_spec("mcp"):
        parser.error("--require-mcp needs the optional MCP SDK")
    modules = [
        "__main__",
        "test_entrypoints",
        "test_hooks",
        "test_http",
        "test_mcp",
        "test_proxy",
        "test_shared_runtime",
        "test_receipts",
        "test_section_read",
        "test_versions",
    ]
    with TemporaryDirectory() as folder, patch.dict(os.environ, isolated(Path(folder)), clear=True):
        suite = unittest.defaultTestLoader.loadTestsFromNames(modules)
        result = unittest.TextTestRunner().run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
