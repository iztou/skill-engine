"""The read-only view must never mistake today's library for a historical one."""
import json
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from skill_engine.governance.inventory import collect


class InventoryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = h = Path(tmp.name).resolve()
        env = patch.dict(os.environ, HOME=str(h), CODEX_HOME=str(h / ".codex"))
        env.start()
        self.addCleanup(env.stop)
        self.root = h / ".skills-manager"
        self.base = self.root / "skills" / "catalog-card"
        self.base.mkdir(parents=True)
        self.guide = self.base / "SKILL.md"
        self.guide.write_text("---\nname: catalog-card\n---\noriginal")
        self.link = h / ".agents/skills/catalog-card"
        self.link.parent.mkdir(parents=True)
        self.link.symlink_to(self.base)
        self.file = self.root / "skills-manager.db"
        self.db = db = sqlite3.connect(self.file)
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE skills (id,name,description,central_path,enabled,status,source_type,
              source_ref,source_ref_resolved,source_branch,source_subpath,source_revision,update_status);
            CREATE TABLE skill_tags (skill_id,tag);
            CREATE TABLE skill_targets (skill_id,tool,target_path,mode,status);
            CREATE TABLE scenarios (id,name);
            CREATE TABLE scenario_skills (scenario_id,skill_id);
            CREATE TABLE skill_notes (skill_id,note);
            INSERT INTO skill_tags VALUES ('1','business');
            INSERT INTO scenarios VALUES ('77','work');
            INSERT INTO scenario_skills VALUES ('77','1');
            INSERT INTO skill_notes VALUES ('1','private note not for reports');
        """)
        db.execute("INSERT INTO skills VALUES ('1','catalog-card','description',?,1,'ok','git',"
                   "'owner/catalog','https://github.com/owner/catalog.git','trunk','sub/card','abc1234','unknown')",
                   (str(self.base),))
        for agent in ("agents_shared", "second"):
            db.execute("INSERT INTO skill_targets VALUES ('1',?,?,'symlink','ok')", (agent, str(self.link)))
        db.commit()

    def first(self):
        return collect(self.root)["skills"][0]

    def test_count_shared_once_and_keep_logical_deployments(self):
        result = collect(self.root)
        self.assertEqual(result["summary"]["deployments"], 2)
        self.assertEqual(result["summary"]["paths"], 1)
        row, = result["skills"]
        self.assertEqual(row["codex"], "linked")
        self.assertEqual(row["tags"], ["business"])
        self.assertTrue(row["has_note"])
        self.assertNotIn("private note", str(row))
        self.assertEqual(row["presets"], ["work"])
        self.assertEqual(row["path"], "sub/card")
        self.assertEqual(row["repo"], "owner/catalog")
        self.assertEqual(row["revision"], "abc1234")
        self.assertTrue(row["hash"])
        (self.home / ".codex").mkdir()
        (self.home / ".codex/config.toml").write_text('[[skills.config]]\nname="catalog-card"\nenabled=false')
        self.assertEqual(self.first()["codex"], "disabled")

    def test_external_takeover_and_broken_link(self):
        self.link.unlink()
        app = self.home / "application"
        app.mkdir()
        (app / "SKILL.md").write_text("third party")
        self.link.symlink_to(app)
        row = self.first()
        self.assertEqual(row["codex"], "collision")
        self.assertEqual(row["deployments"][0]["status"], "collision")
        self.assertTrue(row["warnings"])
        self.assertEqual(self.link.readlink(), app)
        (app / "SKILL.md").unlink()
        app.rmdir()
        self.assertEqual(self.first()["deployments"][0]["status"], "broken")

    def test_copy_not_confused_with_link(self):
        self.link.unlink()
        shutil.copytree(self.base, self.link)
        self.db.execute("UPDATE skill_targets SET mode='copy'")
        self.db.commit()
        self.assertEqual(self.first()["deployments"][0]["status"], "copy_equal")
        (self.link / "edited").write_text("extra")
        self.assertEqual(self.first()["deployments"][0]["status"], "copy_changed")

    def test_snapshot_relocates_with_no_live_fallback_even_when_files_missing(self):
        bk = self.home / "backup"
        shutil.copytree(self.root, bk)
        self.guide.write_text("today")
        self.link.unlink()
        row, = collect(bk, snapshot=True)["skills"]
        self.assertIn("original", row["guide"])
        self.assertEqual(row["codex"], "unknown")
        self.assertEqual(row["deployments"][0]["status"], "recorded")
        self.assertFalse(collect(bk)["skills"][0]["readable"])
        (bk / "skills/catalog-card/SKILL.md").unlink()
        row, = collect(bk, snapshot=True)["skills"]
        self.assertFalse(row["readable"])
        self.assertFalse(row["hash"])
        self.assertTrue(row["warnings"])

    def test_unsafe_source_cannot_leak_or_get_complete_hash(self):
        self.db.execute("UPDATE skills SET source_ref='https://u:secret@github.com/user/p.git',source_ref_resolved=NULL")
        self.db.commit()
        (self.base / "scripts").symlink_to(self.home)
        result = self.first()
        self.assertNotIn("secret", str(result))
        self.assertFalse(result["hash"])
        self.assertTrue(result["warnings"])
        self.guide.unlink()
        self.guide.symlink_to(self.file)
        self.assertFalse(self.first()["readable"])

    def test_fingerprint_includes_attachments_and_executable_bit(self):
        script = self.base / "tool.sh"
        script.write_text("echo hi")
        a = self.first()["hash"]
        script.write_text("echo bye")
        b = self.first()["hash"]
        script.chmod(0o700)
        self.assertEqual(len({a, b, self.first()["hash"]}), 3)

    def test_snapshot_never_follows_outside_library_or_guide(self):
        bk = self.home / "copy"
        bk.mkdir()
        shutil.copy(self.file, bk / self.file.name)
        (bk / "skills").symlink_to(self.root / "skills")
        with self.assertRaises(ValueError):
            collect(bk, snapshot=True)
        (bk / "skills").unlink()
        (bk / "skills").mkdir()
        (bk / "skills/catalog-card").symlink_to(self.base)
        self.assertFalse(collect(bk, snapshot=True)["skills"][0]["readable"])

    def test_wal_reads_committed_and_creates_no_sidecars(self):
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("UPDATE skills SET description='latest'")
        self.db.commit()
        self.db.execute("UPDATE skills SET description='pending'")
        before = {p.name: p.read_bytes() for p in self.root.glob("skills-manager.db*")}
        self.assertEqual(self.first()["description"], "latest")
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.glob("skills-manager.db*")})
        self.assertEqual(collect(self.root, snapshot=True)["skills"][0]["description"], "latest")

    def test_standalone(self):
        local = self.home / "portable"
        base = local / "skills/catalog-card"
        shutil.copytree(self.base, base)
        (local / "skill-engine.json").write_text(json.dumps({"type": "directory", "schema": 1, "library": "skills", "workspace": "workspace"}))
        report = collect(local)
        self.assertEqual(report["mode"], "directory")
        self.assertEqual(report["summary"]["total"], 1)
        self.assertEqual(report["summary"]["git"], 0)
        self.assertFalse((local / "workspace").exists())

    def test_indirect_visibility_and_application_takeover(self):
        first = self.first()
        self.assertIn("codex", first["shared_agents"])
        self.assertEqual(first["counts"]["markdown"], 1)
        self.assertEqual(first["executables"], [])
        app = self.home / "Applications/Desk.app/Contents/Resources/skills/catalog-card"
        app.mkdir(parents=True)
        (app / "SKILL.md").write_text("Bundled")
        self.link.unlink()
        self.link.symlink_to(app)
        report = collect(self.root)
        self.assertEqual(report["skills"][0]["deployments"][0]["application"], "Desk")
        self.assertEqual(report["summary"]["conflicts"], 1)
        self.assertEqual(report["matrix"][0]["paths"], 1)
        self.assertEqual(report["summary"]["source_types"], {"git": 1})
        self.assertEqual(collect(self.root, snapshot=True)["skills"][0]["deployments"][0]["application"], "")

    def test_disabled_skills_are_still_physical_assets(self):
        self.db.execute("UPDATE skills SET enabled=0 WHERE id='1'")
        self.db.commit()
        row = self.first()
        self.assertFalse(row["enabled"])
        self.assertTrue(row["readable"])
        self.assertTrue(row["warnings"])

    def test_standalone_inventory_limit_and_empty_names(self):
        local = self.home / "portable"
        base = local / "skills/catalog-card"
        shutil.copytree(self.base, base)
        (local / "skills/b").mkdir()
        (local / "skill-engine.json").write_text(json.dumps({"type":"directory","schema":1,"library":"skills","workspace":"workspace"}))
        with patch("skill_engine.governance.inventory.MAX_LIBRARY",1):
            with self.assertRaises(ValueError):
                collect(local)

    def test_framework_resources_and_application_entries_stay_out_of_manager_totals(self):
        root = self.home / "Applications/Helper.app/Contents/Frameworks/Runtime.framework/Versions"
        app = root / "1.2.3/Resources/ego-skills/ego-browser"
        app.mkdir(parents=True)
        (app / "SKILL.md").write_text("---\nname: ego-browser\nversion: 1.2.4\ndescription: A tool\n---\nhello")
        pointer = self.home / ".local/share/ego/ego-skills"
        pointer.parent.mkdir(parents=True)
        pointer.symlink_to(app)
        self.link.unlink()
        self.link.symlink_to(pointer)
        with patch("skill_engine.sources.EGO_ROOT",root):
            live = collect(self.root)
            self.assertEqual(live["summary"]["total"],1)
            self.assertEqual(live["applications"][0]["version"],"1.2.4")
            self.assertEqual(live["skills"][0]["deployments"][0]["application"], "Helper")
            self.assertEqual(collect(self.root,snapshot=True)["applications"],[])
            pointer.unlink()
            pointer.symlink_to(self.base)
            self.assertFalse(collect(self.root)["applications"])
