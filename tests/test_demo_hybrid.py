"""Exercise both entry points without an installed engine, agent or model."""
from contextlib import closing
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlsplit


DEMO = Path(__file__).resolve().parents[1] / "examples/demo/hybrid_demo.py"


class HybridDemoTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.cmd = [sys.executable, "-I", "-S", "-B", str(DEMO)]
        self.env = dict(HOME=str(self.root), CODEX_HOME=str(self.root / ".codex"),
                        TMPDIR=str(self.root), PATH=os.environ["PATH"])

    def test_check_uses_only_the_standard_library_and_cleans_up(self):
        result = subprocess.run([*self.cmd, "--check"], cwd=self.root, env=self.env,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), dict(turns=1, reads=1, loaded=["release-notes"],
                                                        state="first", evidence="unknown"))
        self.assertFalse(result.stderr)
        self.assertFalse(list(self.root.iterdir()))

    def test_follow_up_and_manual_review_use_the_same_temporary_console(self):
        output = self.root / "terminal.txt"
        with output.open("w") as out, subprocess.Popen(
                self.cmd, cwd=self.root, env=self.env, stdout=out,
                stderr=subprocess.PIPE, text=True) as process:
            try:
                self.assertTrue(select.select([process.stderr], [], [], 15)[0], "no console URL")
                url = urlsplit(process.stderr.readline().removeprefix("Skill Engine console ").strip())
                self.assertEqual(url.hostname, "127.0.0.1")
                self.assertTrue(url.fragment)

                def post(action, **data):
                    with closing(HTTPConnection(url.hostname, url.port, timeout=5)) as conn:
                        conn.request("POST", "/api/" + action, json.dumps(data),
                                     {"Authorization": "Bearer " + url.fragment,
                                      "Content-Type": "application/json"})
                        response = conn.getresponse()
                        self.assertEqual(response.status, 200)
                        return json.loads(response.read())

                info = post("init")
                self.assertEqual((info["backend"], info["count"]), ("directory", 4))
                self.assertTrue(Path(info["workspace"]).is_relative_to(self.root))
                calls = post("hybrid")
                self.assertEqual((calls["turns"], calls["reads"], calls["errors"]), (1, 1, 0))
                read, preview = calls["items"]
                self.assertEqual((preview["action"], read["action"]), ("initial", "load_skill"))
                self.assertEqual(read["skill"], "release-notes")
                self.assertTrue(read["parts"])
                turn, = post("evaluation")["items"]
                self.assertEqual((preview["batch"], read["batch"]), (turn["batch"], turn["batch"]))
                self.assertIsNone(turn["passed"])
                self.assertIn("Return a draft without publishing it.", output.read_text(encoding="utf-8"))
                post("evaluate", initial=turn["initial"], batch=turn["batch"],
                     expected=["release-notes"], passed=True)
                review = post("evaluation", evidence="manual")
                self.assertEqual(review["stats"]["passed"], 1)
                self.assertEqual(review["items"][0]["missing"], [])
                process.send_signal(signal.SIGINT)
                self.assertEqual(process.wait(timeout=10), 0)
            finally:
                if process.poll() is None:
                    process.kill()
        self.assertEqual(list(self.root.iterdir()), [output])
