"""A service upgraded without opening the console still protects previously approved guides."""

from pathlib import Path
import shutil
import unittest
from unittest.mock import patch, Mock
from contextlib import contextmanager
import os

import test_versions
from skill_engine import resident


class Boot(unittest.TestCase):
    for method in ("setUp", "fixture", "register", "post", "begin", "record", "history"):
        locals()[method] = getattr(test_versions.Updates, method)

    def test_warmup_seeds_only_still_matching_guides_once(self):
        self.begin()
        shutil.rmtree(self.versions)  # simulate a pre-history release in the disposable workspace
        self.guide.write_bytes(self.original + b"\nnew upstream")
        server = Mock()
        oldmask = os.umask(0o077)
        self.addCleanup(os.umask, oldmask)
        self.live.index = Mock()

        @contextmanager
        def mock_server(*args):
            yield server

        with (
            patch.object(resident, "desktop_service", return_value=self.live),
            patch.object(resident, "bound_server", mock_server),
        ):
            resident.run(self.home)
            resident.run(self.home)
        self.assertEqual(server.serve_forever.call_count, 2)
        self.assertEqual(self.history(), [])
        self.assertEqual(self.record()["status"], "changed")
        self.assertEqual(len(list((self.versions / "objects").glob("*/SKILL.md"))), 1)
        peer = next(x for x in self.post("source_health", agent="codex")["items"] if x["label"] != self.label)
        self.assertEqual((peer["archive"], peer["approved"]), ("verified", 1))
        self.assertEqual(self.post("records")["total"], 0)

    def test_stage_segmented_opt_in_never_writes_client_settings(self):
        before = self.config.read_bytes()
        self.post("stage", 400, agent="pi", mode="segmented", revision=0, shared=True)
        self.post("stage", 400, agent="pi", mode="segmented", revision=0, external="ignored")
        r = self.post("stage", agent="pi", mode="segmented", revision=0)
        pi = next(c for c in r["clients"] if c["id"] == "pi")
        self.assertEqual(pi["host"], dict(auto_trigger=True, inject=True, section=True, receipts=False))
        for f in pi["files"]:
            self.assertTrue(Path(f["path"]).is_relative_to(self.work))
        script = next(f for f in pi["files"] if f["name"] == "pi-extension.mjs")
        text = Path(script["path"]).read_text()
        self.assertIn("--segmented", text)
        self.assertNotIn("--shared-root", text)
        self.assertEqual(self.config.read_bytes(), before)
