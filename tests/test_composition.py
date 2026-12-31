"""Composition state and preview never write a live or unselected library."""
from pathlib import Path
import os
import sqlite3
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from skill_engine.composition import visibility


class Visibility(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / ".skill-engine" / "compositions" / "ponytail-quality"

    def test_missing_does_not_create_a_directory(self):
        self.assertIsNone(visibility(self.home))
        self.assertFalse(self.root.exists())

    def test_no_fallback_to_unfiltered_when_record_is_corrupt_or_linked(self):
        self.root.mkdir(parents=True)
        record = self.root / "state.json"
        for raw in ["{", "{}", "null", '{"schema":1,"name":"other"}']:
            record.write_text(raw)
            with self.assertRaises(ValueError):
                visibility(self.home)
        record.unlink()
        record.symlink_to(self.home / "missing")
        with self.assertRaises(ValueError):
            visibility(self.home)


class Preview(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.user = Path(temp.name).resolve()
        env = patch.dict(os.environ, HOME=str(self.user), CODEX_HOME=str(self.user / ".codex"))
        env.start()
        self.addCleanup(env.stop)
        self.home = self.user / ".skills-manager"
        self.dest = self.user / ".agents/skills"
        self.dest.mkdir(parents=True)
        (self.home / "skills").mkdir(parents=True)
        self.db = sqlite3.connect(self.home / "skills-manager.db")
        self.addCleanup(self.db.close)
        self.db.executescript("""
        CREATE TABLE skills (id,name,description,central_path,enabled,status,source_type,
          source_ref,source_subpath,source_branch,source_revision,update_status);
        CREATE TABLE skill_tags (skill_id,tag);
        CREATE TABLE skill_targets (skill_id,tool,target_path,mode,status);
        """)
        for name in ("ponytail-audit", "ponytail-review"):
            path = self.home / "skills" / name
            path.mkdir()
            (path / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Test\n---\nReview {name}.\n")
            self.db.execute("INSERT INTO skills VALUES (?,?,?, ?,1,'ok','git',?,?,null,?,'up_to_date')",
                            (name + "-id", name, "input", str(path), "https://github.com/example/ponytail",
                             "skills/" + name, "a" * 40))
            (self.dest / name).symlink_to(path, target_is_directory=True)
            for agent in ("agents_shared", "cline", "warp"):
                self.db.execute("INSERT INTO skill_targets VALUES (?,?,?,'symlink','ok')",
                                (name + "-id", agent, str(self.dest / name)))
        self.db.commit()
        from skill_engine.composition_sync import Compositions
        self.service = Compositions(self.home)

    def test_preview_is_pure_and_member_changes_invalidate_it(self):
        info = self.service.status()
        self.assertEqual(info["state"], "available")
        self.assertFalse(info["writable"])
        self.assertIn("codex", info["shared"])
        self.assertEqual(len(info["targets"]), 3)
        plan = self.service.preview("create")
        self.assertIn("references/audit.md", plan["diff"])
        self.assertEqual(plan, self.service.preview("create"))
        self.assertFalse((self.home / ".skill-engine").exists())
        with self.assertRaises(PermissionError):
            self.service.apply("create", plan["token"])
        (self.dest / "ponytail-review/SKILL.md").open("a").close()
        self.db.execute("UPDATE skills SET source_revision=?", ("b" * 40,))
        self.db.commit()
        self.assertNotEqual(plan["token"], self.service.preview("create")["token"])
        self.assertFalse((self.home / ".skill-engine").exists())

    def test_coherence_safety_and_collisions(self):
        self.db.execute("UPDATE skills SET source_revision=? WHERE name='ponytail-review'", ("b" * 40,))
        self.db.commit()
        self.assertEqual(self.service.status()["state"], "blocked")
        self.db.execute("UPDATE skills SET source_revision=?", ("a" * 40,))
        self.db.commit()
        (self.dest / "ponytail-quality").symlink_to(self.user / "missing")
        self.assertEqual(self.service.status()["state"], "blocked")
        (self.dest / "ponytail-quality").unlink()
        self.db.execute("DELETE FROM skill_targets WHERE tool='cline' AND skill_id='ponytail-review-id'")
        self.db.commit()
        self.assertEqual(self.service.status()["state"], "blocked")

    def test_console_and_cli_are_opt_in(self):
        from skill_engine.cli import parser, execute
        from skill_engine.console import Console
        parse = parser().parse_args
        common = ["--home", str(self.home)]
        console = Console(parse(["console", *common, "--workspace", str(self.user / "work")]))
        self.assertFalse(console.call("composition_status", {})["writable"])
        with self.assertRaises(ValueError):
            console.call("composition_preview", {"op": "create", "cli": "/tmp/not-allowed"})
        with self.assertRaises(PermissionError):
            Console(parse(["console", *common, "--governance-only"])).call("composition_status", {})
        result = execute(parse(["composition", "preview", "create", *common]))
        self.assertEqual(result["token"], console.call("composition_preview", {"op": "create"})["token"])
        self.assertFalse((self.home / ".skill-engine").exists())

    def test_unrelated_library_cannot_write(self):
        from skill_engine.manager_actions import ManagerActions
        with self.assertRaises((PermissionError, ValueError)):
            ManagerActions(self.user / "backup", Path("/usr/bin/true"))

    def test_live_governance_recognizes_published_members_but_snapshot_is_independent(self):
        from skill_engine.composition import NAME, MEMBERS, folder, save
        from skill_engine.composition_builder import build, digest
        from skill_engine.governance.analysis import analyze
        paths = {n: self.home / "skills" / n for n in MEMBERS}
        files = build(paths)
        path = self.home / "skills" / NAME
        (path / "references").mkdir(parents=True)
        for key, content in files.items():
            (path / key).write_bytes(content)
        self.db.execute("INSERT INTO skills VALUES ('combo',?,?,?,1,'ok','local','generated',null,null,null,null)",
                        (NAME, "quality", str(path)))
        self.db.execute("DELETE FROM skill_targets")
        for n in MEMBERS:
            (self.dest / n).unlink()
        (self.dest / NAME).symlink_to(path, target_is_directory=True)
        self.db.execute("INSERT INTO skill_targets VALUES ('combo','agents_shared',?,'symlink','ok')",
                        (str(self.dest / NAME),))
        self.db.commit()
        folder(self.home).mkdir(parents=True)
        save(self.home, dict(schema=1, name=NAME, id="combo", active=True,
                             members={n:n+"-id" for n in MEMBERS}, version=digest(files)))
        report = analyze(self.home)
        self.assertEqual(report["summary"]["combinations"], 0)
        self.assertEqual({s["composition_role"] for s in report["skills"]}, {"member", "entry"})
        for row in report["skills"]:
            self.assertTrue(row["protected"])
            self.assertEqual(row["advice"]["retention"], "keep")
            self.assertIn("组合", row["advice"]["assessment"]["why"])
        backup = analyze(self.home, snapshot=True)
        self.assertFalse(any("composition_role" in r for r in backup["skills"]))

    def test_previews_stop_on_non_default_codex_conflict(self):
        alt = self.user / "alt"
        (alt / "skills/ponytail-review").mkdir(parents=True)
        with patch.dict(os.environ, CODEX_HOME=str(alt)):
            self.assertEqual(self.service.status()["state"], "blocked")

    def test_cross_library_or_wrong_skill_recovery_record_fails_before_refresh(self):
        from skill_engine.composition import NAME, MEMBERS, folder, save, read_state
        folder(self.home).mkdir(parents=True)
        goal = dict(schema=1, name=NAME, id="combo", active=True, members={n:n+"-id" for n in MEMBERS},
                    version="a"*64, root=str(self.dest), agents=["agents_shared"], binding={})
        for edits in ({"id":"another-local"}, {"members":dict(goal["members"], **{MEMBERS[0]:"other"})},
                      {"agents":["other"]}, {"root":"/elsewhere"}, {"active":False}):
            save(self.home, dict(schema=1, pending="sync", previous=dict(goal, **edits), goal=goal))
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                read_state(self.home)
