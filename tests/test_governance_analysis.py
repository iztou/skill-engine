"""End-to-end command tests. A backup cannot borrow the result of a later cleanup."""
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from skill_engine.cli import parser, execute
from skill_engine.distribution import package_data


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = h = Path(tmp.name).resolve()
        env = patch.dict(os.environ, HOME=str(h), CODEX_HOME=str(h / ".codex"))
        env.start()
        self.addCleanup(env.stop)
        self.root = h / "snapshot"
        self.base = self.root / "skills/foo"
        self.base.mkdir(parents=True)
        self.guide = self.base / "SKILL.md"
        self.guide.write_text("---\nname: foo\n---\n# Coverage\nPrivate body XXXXXX")
        (self.root / "foo.result").write_text("evil/answer")
        db = sqlite3.connect(self.root / "skills-manager.db")
        db.execute("CREATE TABLE skills (id,name,description,central_path,enabled,status,source_type)")
        db.execute("INSERT INTO skills VALUES ('123','foo','resource manager',?,1,'ok','import')", (str(self.base),))
        db.commit()
        db.close()
        self.lock = h / "skills-lock.json"
        self.lock.write_text(json.dumps({"skills":{"foo":{"source":"a/b", "skillPath":"lib/foo/SKILL.md"}}}))
        (h / ".codex").mkdir()
        (h / ".codex/AGENTS.md").write_text("先读取 ~/.codex/skills/foo/SKILL.md")
        self.opts = ["--snapshot", self.root]

    def run_scan(self, *more):
        args = parser().parse_args(["governance", *map(str, self.opts + list(more))])
        return execute(args)

    def stamp(self):
        return {p.relative_to(self.home): (p.stat().st_mtime_ns, p.read_bytes())
                for p in self.home.rglob("*") if p.is_file()}

    def test_backup_isolated_by_default_public_result_and_no_writes(self):
        before = self.stamp()
        with patch("subprocess.run", side_effect=AssertionError("unexpected command")):
            report = self.run_scan()
            row, = report["skills"]
            self.assertEqual(row["candidates"], [])
            self.assertFalse(row["protected"])
            self.assertEqual(row["codex"], "unknown")
            self.assertEqual(report["summary"]["pairs"], 0)
            self.assertEqual(row["advice"]["action"], "review")
            self.assertNotIn("evil/answer", json.dumps(report))
            self.assertNotIn("XXXXXX", json.dumps(report))
            self.assertFalse({"guide","blobs","base","sync"}.intersection(row))
            extra = self.run_scan("--evidence-home", self.home)
        self.assertEqual(extra["summary"]["locked"], 1)
        self.assertEqual(extra["skills"][0]["upstream"]["status"], "unknown")
        self.assertEqual(extra["skills"][0]["advice"]["action"], "keep")
        self.assertTrue(extra["skills"][0]["protected"])
        self.assertEqual(before, self.stamp())

    def test_live_reads_evidence_and_flags_multiple_aliases(self):
        self.opts = ["--home", self.root]
        report = self.run_scan()
        row, = report["skills"]
        self.assertEqual(row["candidates"][0]["path"], "lib/foo")
        self.assertEqual(report["mode"], "live")
        self.assertTrue(row["protected"])

    def test_preferences_expire_on_package_change(self):
        p = self.home / "preference.json"
        h = self.run_scan()["skills"][0]["hash"]
        p.write_text(json.dumps(dict(schema=1, decisions={"123": dict(value="keep", hash=h)})))
        self.assertEqual(self.run_scan("--preferences", p)["skills"][0]["advice"]["action"], "keep")
        (self.base / "tool.py").write_text("raise AssertionError()")
        after = self.run_scan("--preferences", p)
        self.assertFalse(after["skills"][0]["preference"])
        self.assertIn("偏好", str(after["warnings"]))
        p.write_text('{"schema": 1, "decisions":{"123":{"value":"delete"}}}')
        with self.assertRaises(ValueError):
            self.run_scan("--preferences", p)

    def test_usage_is_optional_name_level_normal_traffic_only(self):
        self.opts = ["--home", self.root]
        log = self.home / "work"
        log.mkdir()
        self.assertIsNone(self.run_scan("--workspace", log)["skills"][0]["usage"])
        self.assertEqual(list(log.iterdir()), [])
        db = sqlite3.connect(log / "events.sqlite")
        db.executescript("""
            CREATE TABLE events(id,source,decision,skill);
            CREATE TABLE event_flags(event_id,feedback,critical,traffic);
            INSERT INTO events VALUES(1,'debug','select','foo'),(2,'desktop','select','foo'),
              (3,'hook','resident','foo'),(4,'http','none','foo'),(5,'mcp','select','foo');
            INSERT INTO event_flags VALUES(2,'wrong',1,'test'),(3,'correct',1,'normal'),(5,'',0,'unknown');
        """)
        db.close()
        before = self.stamp()
        row, = self.run_scan("--workspace", log)["skills"]
        self.assertEqual(row["usage"], dict(critical=1, positive=1, negative=0, selections=1))
        self.assertEqual(before, self.stamp())
        self.opts = ["--snapshot", self.root]
        with self.assertRaises(ValueError):
            self.run_scan("--workspace", log)

    def test_no_fallback_or_cache_and_source_args_validated(self):
        self.assertEqual(self.run_scan("--lock", self.lock)["summary"]["locked"], 1)
        with self.assertRaises(ValueError):
            self.run_scan("--repo", "https://user:secret@github.com/a/b=/etc")
        with self.assertRaises(ValueError):
            self.run_scan("--repo", "a/b=/tmp", "--repo", "A/B=/tmp")
        before = self.stamp()
        for invalid in (self.root / "missing", self.home):
            self.opts = ["--snapshot", invalid]
            with self.assertRaises((OSError,ValueError)):
                self.run_scan()
        self.assertEqual(before, self.stamp())

    def test_embedded_in_release(self):
        data = package_data()
        for path in ("governance/analysis.py", "governance/__init__.py", "governance/assessment.py",
                     "governance/material.py", "web/governance.js", "web/governance.css"):
            self.assertIn("skill_engine/"+path, data.keys())

    def test_simplification_includes_optional_entries_and_respects_preferences(self):
        db = sqlite3.connect(self.root/"skills-manager.db")
        db.execute("UPDATE skills SET description='Static reference card'")
        db.commit()
        db.close()
        first = self.run_scan()
        summary = first["summary"]["simplification"]
        self.assertEqual(summary,dict(total=1,intents={"optional":1},successors={"none":1},asset_review=0))
        self.assertNotIn("XXXXXX",json.dumps(first))
        skill, = first["skills"]
        self.assertTrue(skill["advice"]["assessment"]["losses"])
        prefs = self.home / "choices.json"
        for choice in ("keep","ignore"):
            prefs.write_text(json.dumps(dict(schema=1,decisions={"123":dict(value=choice,hash=skill["hash"])})))
            report = self.run_scan("--preferences",prefs)
            self.assertEqual(report["summary"]["simplification"]["total"],0)
            self.assertTrue(report["skills"][0]["advice"]["assessment"]["why"])

    def test_snapshot_console_does_not_open_live_library_or_initialize_workspace(self):
        from skill_engine.console import Console
        import time
        before = self.stamp()
        args = parser().parse_args(["console", "--home", str(self.home / "no-library"),
                                    "--workspace", str(self.home / "never-created"),
                                    "--governance-snapshot", str(self.root)])
        with patch("skill_engine.console.Workspace", side_effect=AssertionError("workspace write")):
            ui = Console(args)
            self.assertTrue(ui.call("init", {})["governance_only"])
            for op in ("toggle", "add", "discover", "source_save", "debug", "stats"):
                with self.assertRaises(PermissionError):
                    ui.call(op, {})
            params = ui.call("governance_start", {"online": False})
            end = time.monotonic()+4
            while time.monotonic() < end:
                data = ui.call("governance_status", params)
                if data["state"] != "running":
                    break
                time.sleep(.02)
            self.assertEqual(data["report"]["mode"], "snapshot")
            self.assertFalse(data["report"]["inputs"]["usage"])
        self.assertEqual(before, self.stamp())

    def test_public_search_is_separate_from_online_and_never_implicit(self):
        with self.assertRaises(ValueError):
            self.run_scan("--search-github")
        with patch("skill_engine.governance.provenance.public_repos") as search:
            self.run_scan("--online")
            search.assert_not_called()
            search.return_value = ["example/foo"]
            with patch("skill_engine.governance.git_history._clone", side_effect=OSError()):
                row, = self.run_scan("--online","--search-github")["skills"]
            search.assert_called_once_with("foo")
            self.assertEqual(row["candidates"][0]["kind"],"search")
            self.assertNotEqual(row["upstream"]["confidence"],"confirmed")
