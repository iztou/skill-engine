"""Fail closed on duplicate, incomplete or unarchived desktop samples."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import replay_desktop_v2 as replay


class Recovery(TestCase):
    def setUp(self):
        self.cases = json.loads(replay.CASES.read_text())
        self.base = Path(self.enterContext(TemporaryDirectory()))
        self.row = dict(id="D01", group="single", archived=True, ok=False, infra="TimeoutError")
        (self.base/"created-threads").write_text("one\n")
        (self.base/"D01.json").write_text(json.dumps(self.row))

    def test_continue_omits_attempted_including_timeout(self):
        self.assertEqual(replay.remaining(self.cases,self.base), self.cases[1:])
        (self.base/"D03.json").write_text(json.dumps(dict(self.row,id="D03")))
        with self.assertRaises(ValueError):
            replay.remaining(self.cases,self.base)

    def test_reject_corrupt_predecessors(self):
        for patch in [dict(archived=False),dict(group="none"),dict(id="D02")]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                (self.base/"D01.json").write_text(json.dumps(dict(self.row,**patch)))
                replay.remaining(self.cases,self.base)

    def test_reject_incomplete_journal(self):
        (self.base/"created-threads").write_text("one\ntwo\n")
        with self.assertRaises(ValueError):
            replay.remaining(self.cases,self.base)

    def test_interruption_is_accounted_but_never_creates_a_receipt_or_a_pass(self):
        from test_cooperation import host, Selection
        from skill_engine import cooperation
        service=host(self)
        service.agent, service.source="codex","desktop"
        work=service.workspace
        result=cooperation.offer(service,Selection.question,can_choose=True)
        ref=result["groups"][0]["candidates"][0]["reference"]
        read=cooperation.choose(service,ref)
        replay.recover_counts(self.row,work,0)
        self.assertEqual(self.row["returned_bytes"],read["bytes"])
        self.assertEqual(self.row["initial_bytes"],result["bytes"])
        self.assertEqual(self.row["verified_bytes"],0)
        self.assertEqual(self.row["unverified_reads"],1)
        self.assertFalse(self.row["ok"])
        self.assertEqual(work.events.stats(traffic="test")["total"],1)
