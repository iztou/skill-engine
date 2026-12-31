"""Hermetic lifecycle tests. No installed agent or Skills Manager is required."""

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from skill_engine.manager import Manager
from skill_engine.service import Service
from skill_engine.workspace import Workspace

ROOT = Path(__file__).resolve().parents[1]


class PortableTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / "stand alone"
        self.library = self.home / "skills"
        self.work = self.home / "workspace"
        self.launcher = self.home / "skill-engine.pyz"
        self.marker = self.home / "skill-engine.json"
        self.archive = self.base / "my backup.zip"
        self.env = dict(
            HOME=str(self.base),
            CODEX_HOME=str(self.base / ".codex"),
            PATH=os.environ["PATH"],
            PYTHONDONTWRITEBYTECODE="1",
        )
        temp_env = patch.dict(os.environ, self.env)
        temp_env.start()
        self.addCleanup(temp_env.stop)

    def command(self, *tokens, installed=False, fails=False):
        cmd = (
            [sys.executable, "-I", "-B", str(self.launcher)]
            if installed
            else [sys.executable, "-B", "-m", "skill_engine"]
        )
        proc = subprocess.run(
            [*cmd, *map(str, tokens)],
            timeout=15,
            cwd=self.base if installed else ROOT,
            env=self.env,
            capture_output=True,
            text=True,
        )
        if fails:
            self.assertEqual(proc.returncode, 1, proc.stderr)
            self.assertFalse(proc.stdout)
            return json.loads(proc.stderr)["error"]
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def guide(self, name="demo", root=None, extra=""):
        path = (root or self.library) / name
        path.mkdir(parents=True)
        (path / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: Portable guide\n{extra}---\n# Hello · 你好"
        )
        return path

    def standalone_marker(self):
        self.library.mkdir(parents=True)
        self.marker.write_text(
            json.dumps(dict(schema=1, type="directory", library="skills", workspace="workspace"))
        )

    def test_marker_enables_directory_and_project_resolution(self):
        self.standalone_marker()
        demo = self.guide()
        self.guide("manual", extra="disable-model-invocation: true\n")
        project = self.base / "project"
        scoped = self.guide("project-only", project)
        ws = Workspace(self.work)
        (self.work / "sources.toml").write_text(
            '[[sources]]\nname="project-only"\nprovider="Local project"\nkind="project"\n'
            f'path="{scoped}"\nroot="{project}"\n'
        )
        service = Service(self.home, "generic", workspace=ws)
        self.assertEqual(Manager(self.home).backend, "directory")
        self.assertEqual(
            service.call("route", dict(query="demo", read=True))["document"]["content"],
            (demo / "SKILL.md").read_text(),
        )
        self.assertEqual(service.call("route", dict(query="manual"))["decision"], "blocked")
        self.assertNotIn("document", service.call("route", dict(query="project-only", read=True)))
        service.project = project
        self.assertEqual(
            service.call("route", dict(query="project-only", read=True))["origin"]["kind"], "project"
        )
        self.assertFalse((self.home / "skills-manager.db").exists())
        self.guide("new-doc")
        self.assertEqual(service.call("doctor", {})["skills"], 4)

    def test_invalid_database_never_falls_back(self):
        self.standalone_marker()
        self.guide()
        db = self.home / "skills-manager.db"
        db.write_bytes(b"broken")
        with self.assertRaises((ValueError, sqlite3.DatabaseError)):
            Manager(self.home)
        self.assertEqual(db.read_bytes(), b"broken")
        db.unlink()
        self.marker.unlink()
        with self.assertRaises(sqlite3.OperationalError):
            Manager(self.home)
        self.assertFalse(db.exists())

    def test_directory_disambiguates_manual_bad_and_duplicate_guides(self):
        self.standalone_marker()
        self.guide("compliant")
        self.guide("manual", extra="disable-model-invocation: true\n")
        (self.guide("oversized") / "SKILL.md").write_bytes(b"a" * 100_000)
        (self.guide("empty") / "SKILL.md").write_bytes(b"")
        (self.guide("bad-text") / "SKILL.md").write_bytes(b"\xff")
        report = self.command("doctor", "--home", self.home)
        self.assertEqual((report["skills"], report["invalid_entries"]), (2, 3))
        (self.guide("alias") / "SKILL.md").write_text("---\nname: compliant\n---\nsecond")
        result = self.command("route", "--home", self.home, "--read", "compliant")
        self.assertNotIn("document", result)

    def test_unsafe_links_never_become_skills(self):
        self.standalone_marker()
        guide = self.guide("private", root=self.base / "elsewhere")
        (self.library / "alias").symlink_to(guide, target_is_directory=True)
        (self.library / "other").mkdir()
        (self.library / "other/SKILL.md").symlink_to(guide / "SKILL.md")
        self.assertEqual(Manager(self.home).skills, ())
        self.marker.rename(self.base / "outside.json")
        self.marker.symlink_to(self.base / "outside.json")
        with self.assertRaises(ValueError):
            Manager(self.home)

    def test_install_application_reinstall_and_uninstall(self):
        result = self.command("install", "--home", self.home)
        self.assertEqual(Path(result["workspace"]), self.work)
        self.assertEqual(self.command("doctor", installed=True)["skills"], 0)
        guide = self.guide()
        self.assertEqual(self.command("route", "demo", "--read", installed=True)["decision"], "select")
        self.assertEqual(self.command("doctor", "--home", self.home)["skills"], 1)
        self.command("install", "--home", self.home, fails=True)
        self.assertTrue(self.command("uninstall", "--home", self.home)["preview"])
        self.assertTrue(self.launcher.exists())
        self.command("uninstall", "--home", self.home, "--apply")
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.launcher.exists())
        self.assertTrue((guide / "SKILL.md").is_file())
        self.assertTrue((self.work / "console.sqlite").is_file())
        self.command("install", "--home", self.home)
        self.assertEqual(self.command("doctor", installed=True)["skills"], 1)

    def test_installed_home_keeps_disabled_policy_and_custom_workspace(self):
        work = self.base / "chosen workspace"
        self.command("install", "--home", self.home, "--workspace", work)
        self.guide()
        state = Workspace(work)
        state.register("generic")
        state.change("generic", 0, changes={"demo": "disabled"})
        for args in ((), ("--home", self.home), ("--home=stand alone",), ("--home", "~/stand alone")):
            with self.subTest(args=args):
                result = self.command("route", "demo", "--read", *args, installed=True)
                self.assertEqual((result["decision"], result["reason"]), ("blocked", "policy_disabled"))
                self.assertNotIn("document", result)
                self.assertEqual(self.command("search", "demo", *args, installed=True)["matches"], [])
        self.assertEqual(state.events.page()["total"], 4)
        self.assertFalse(self.work.exists())

    def test_target_installation_supplies_its_own_policy_to_every_launcher(self):
        self.command("install", "--home", self.home)
        self.guide()
        other, work = self.base / "another installation", self.base / "its own workspace"
        self.command("install", "--home", other, "--workspace", work)
        self.guide(root=other / "skills")
        state = Workspace(work)
        state.register("generic")
        state.change("generic", 0, changes={"demo": "disabled"})
        for installed in (False, True):
            with self.subTest(installed=installed):
                result = self.command("route", "demo", "--read", "--home", other, installed=installed)
                self.assertEqual(result["decision"], "blocked")
                self.assertNotIn("document", result)
                self.assertEqual(self.command("search", "demo", "--home", other, installed=installed)["matches"], [])
        self.assertEqual(Workspace(self.work).events.page()["total"], 0)
        self.assertEqual(state.events.page()["total"], 2)

    def test_installed_workspace_override_and_other_home_stay_separate(self):
        self.command("install", "--home", self.home)
        self.guide()
        state = Workspace(self.work)
        state.register("generic")
        state.change("generic", 0, changes={"demo": "disabled"})
        other = self.base / "other"
        self.command("install", "--home", other)
        self.guide(root=other / "skills")
        explicit = self.base / "other workspace"
        for args in (("--workspace", explicit), ("--home", self.home, f"--workspace={explicit}"),
                     ("--home", other), ("--home", self.home, "--home", other)):
            with self.subTest(args=args):
                result = self.command("route", "demo", *args, installed=True)
                self.assertEqual(result["decision"], "select")
        self.assertEqual(Workspace(explicit).events.page()["total"], 2)
        self.assertEqual(state.events.page()["total"], 0)
        self.assertEqual(self.command("route", "demo", "--home", other, "--home", self.home,
                                      installed=True)["decision"], "blocked")

    def test_directory_without_installation_receipt_keeps_workspace_opt_in(self):
        self.standalone_marker()
        self.guide()
        self.assertEqual(self.command("route", "demo", "--home", self.home)["decision"], "select")
        self.assertFalse(self.work.exists())

    def test_console_uses_the_target_workspace_before_the_checkout_default(self):
        from skill_engine.cli import execute, parser

        work = self.base / "selected"
        self.command("install", "--home", self.home, "--workspace", work)
        fallback = self.base / "checkout"
        console = ["console", "--checkout-workspace", str(fallback)]
        with patch("skill_engine.console.serve", side_effect=lambda args: args.workspace):
            self.assertEqual(execute(parser().parse_args(console)), fallback)
            for extra, expected in (([], work), (["--workspace", str(self.work)], self.work)):
                args = parser().parse_args([*console, "--home", str(self.home), *extra])
                self.assertEqual(execute(args), expected)
            self.assertFalse(self.work.exists())

    def test_installed_governance_uses_existing_statistics_without_writing(self):
        self.command("install", "--home", self.home)
        self.guide()
        self.command("route", "demo", installed=True)
        before = {p.name: p.read_bytes() for p in self.work.iterdir() if p.is_file()}
        for args in ((), ("--home", self.home)):
            with self.subTest(args=args):
                report = self.command("governance", *args, installed=True)
                self.assertTrue(report["inputs"]["usage"])
        empty = self.base / "unused"
        report = self.command("governance", "--workspace", empty, installed=True)
        self.assertFalse(report["inputs"]["usage"])
        self.assertFalse(empty.exists())
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.work.iterdir() if p.is_file()})

    def test_task_text_does_not_override_the_installation_scope(self):
        self.command("install", "--home", self.home)
        for prompt in ("--home", "--workspace", "--home=other"):
            result = self.command("route", "--", prompt, installed=True)
            self.assertEqual(result["decision"], "none")
        self.assertEqual(Workspace(self.work).events.page()["total"], 3)

    def test_existing_library_custom_workspace_and_modified_launcher(self):
        library, work = self.base / "existing", self.base / "custom"
        self.guide(root=library)
        self.command("install", "--home", self.home, "--library", library, "--workspace", work)
        self.assertEqual(self.command("doctor", installed=True)["skills"], 1)
        self.assertTrue((work / "events.sqlite").is_file())
        self.assertFalse(self.work.exists())
        self.launcher.write_bytes(b"user changes")
        self.command("uninstall", "--home", self.home, "--apply", fails=True)
        self.assertEqual(self.launcher.read_bytes(), b"user changes")
        self.assertTrue(self.marker.exists())

    def test_install_never_repurposes_manager_or_unrelated_files(self):
        self.library.mkdir(parents=True)
        path = self.home / "skills-manager.db"
        path.write_bytes(b"owned by Skills Manager")
        self.command("install", "--home", self.home, fails=True)
        self.command("install", "--home", self.base / "clone", "--library", self.library, fails=True)
        self.command("install", "--home", self.library / "managed-skill", fails=True)
        self.assertFalse((self.library / "managed-skill").exists())
        self.assertFalse(self.marker.exists())
        self.assertEqual(path.read_bytes(), b"owned by Skills Manager")
        path.unlink()
        self.launcher.write_bytes(b"existing")
        self.command("install", "--home", self.home, fails=True)
        self.assertEqual(self.launcher.read_bytes(), b"existing")

    def populated_workspace(self):
        from skill_engine.version_store import Store, lineage

        ws = Workspace(self.work)
        ws.register("generic")
        ws.change("generic", 0, changes={"demo": "disabled"}, bundle="old-launcher")
        ws.events.add("generic", "cli", {"decision": "none"}, 1, "never stored")
        (self.work / "sources.toml").write_text("ego_lite = false\n")
        (self.work / "sources.toml.bak").write_text("ego_lite = true\n")
        (self.work / "old-launcher").mkdir()
        (self.work / "old-launcher/filter").write_text("old absolute path")
        (self.work / "private-key").write_text("private")
        payload = b"snapshot body"
        digest = hashlib.sha256(payload).hexdigest()
        row = dict(
            name="example",
            kind="external",
            provider="Fixture",
            path=str(self.base),
            root=str(self.base),
            version="",
            priority=0,
            dynamic=True,
            hosts=[],
            intents=["demo"],
            requires=[],
            tasks=[],
            label="Example",
            agents=["codex"],
            guide_sha256=digest,
        )
        store = Store(self.work)
        store.save([store.prepare(row, payload.decode())])
        doc = self.work / "versions/objects" / digest / "SKILL.md"
        history = self.work / "versions/history" / (lineage(row) + ".json")
        return doc, history

    def test_archive_is_scoped_checked_and_restored_into_new_directory(self):
        files = self.populated_workspace()
        self.command("backup", "--workspace", self.work, "--out", self.archive)
        self.assertEqual(self.archive.stat().st_mode & 0o077, 0)
        with zipfile.ZipFile(self.archive) as z:
            self.assertNotIn("private-key", z.namelist())
            self.assertNotIn("old-launcher/filter", z.namelist())
        original = self.archive.read_bytes()
        self.command("backup", "--workspace", self.work, "--out", self.archive, fails=True)
        self.assertEqual(self.archive.read_bytes(), original)
        self.command("restore", "--archive", self.archive, "--workspace", self.work, fails=True)
        target = self.base / "restored"
        self.command("restore", "--archive", self.archive, "--workspace", target)
        ws = Workspace(target)
        self.assertEqual(ws.snapshot("generic")["rules"], {"demo": "disabled"})
        self.assertEqual(ws.events.page()["total"], 1)
        self.assertEqual(ws.agents()["generic"]["bundle"], "")
        for f in (*files, self.work / "sources.toml", self.work / "sources.toml.bak"):
            self.assertEqual(f.read_bytes(), (target / f.relative_to(self.work)).read_bytes())
        for path in [target, target / "versions", *(target / "versions").rglob("*")]:
            self.assertEqual(path.stat().st_mode & 0o077, 0)

    def test_restore_fails_closed_on_tampering_or_unexpected_files(self):
        self.populated_workspace()
        self.command("backup", "--workspace", self.work, "--out", self.archive)
        with zipfile.ZipFile(self.archive) as z:
            entries = {name: z.read(name) for name in z.namelist()}
        target = self.base / "target"
        for name in ("../injected", "sample.sh", "sources.toml", "events.sqlite"):
            with zipfile.ZipFile(self.archive, "w") as dst:
                for key, data in {**entries, name: b"changed"}.items():
                    dst.writestr(key, data)
            self.command("restore", "--archive", self.archive, "--workspace", target, fails=True)
            self.assertFalse((self.base / "injected").exists())
            self.assertFalse(target.exists())

    def test_backup_rejects_links_and_broken_snapshot(self):
        doc, _ = self.populated_workspace()
        doc.write_text("corrupt")
        self.command("backup", "--workspace", self.work, "--out", self.archive, fails=True)
        self.assertFalse(self.archive.exists())
        doc.unlink()
        doc.symlink_to(self.work / "private-key")
        self.command("backup", "--workspace", self.work, "--out", self.archive, fails=True)
        self.assertFalse(self.archive.exists())

    def test_restored_active_snapshots_work_without_the_original_directory(self):
        from skill_engine.source_editor import serialize
        from skill_engine.sources import Registry
        from skill_engine.version_store import Store

        self.command("install", "--home", self.home)
        store = Store(self.work)
        rows = []
        for name in ("alpha", "beta"):
            missing = str(self.base / "removed" / name)
            text = f"---\nname: paired-source\n---\n# {name}"
            row = dict(
                name="paired-source",
                kind="external",
                provider="Fixture",
                path=missing,
                root=missing,
                priority=0,
                dynamic=True,
                hosts=[],
                intents=[name],
                requires=[],
                tasks=[],
                label=name,
                agents=["generic"],
                guide_sha256=hashlib.sha256(text.encode()).hexdigest(),
                snapshot=True,
            )
            store.save([store.prepare(row, text)])
            rows.append(row)
        (self.work / "sources.toml").write_bytes(serialize(Registry(b"", {}), rows, 0, "add"))
        destination = self.base / "moved"
        self.command("migrate", "--workspace", self.work, "--out", destination)
        for row in rows:
            result = self.command(
                "load", "--workspace", destination, "paired-source", "--query", row["label"], installed=True
            )
            self.assertTrue(result["document"]["content"].endswith(row["label"]))
            self.assertFalse(Path(row["path"]).exists())

    def test_migration_preserves_original_and_upgrade_takes_backup(self):
        self.command("install", "--home", self.home)
        self.command("route", "ordinary test", installed=True)
        original = (self.work / "console.sqlite").read_bytes()
        second = self.base / "copy"
        self.command("migrate", "--workspace", self.work, "--out", second)
        self.assertEqual((self.work / "console.sqlite").read_bytes(), original)
        self.assertEqual(Workspace(second).events.page()["total"], 1)
        self.command("upgrade", "--workspace", self.work, "--home", self.home, "--backup", self.archive)
        self.assertTrue(self.archive.is_file())
        self.assertEqual(self.command("doctor", installed=True)["skills"], 0)
        self.assertEqual(Workspace(self.work).events.page()["total"], 1)

    def test_missing_library_and_blocked_local_links(self):
        bad = self.home / "skills"
        bad.parent.mkdir(parents=True)
        outside = self.base / "outside"
        outside.mkdir()
        bad.symlink_to(outside, target_is_directory=True)
        self.command("install", "--home", self.home, fails=True)
        self.assertEqual(list(outside.iterdir()), [])
        bad.unlink()
        self.work.symlink_to(outside, target_is_directory=True)
        self.command("install", "--home", self.home, fails=True)
        self.assertEqual(list(outside.iterdir()), [])

    def test_directory_change_requires_fresh_authorization(self):
        self.standalone_marker()
        file = self.guide() / "SKILL.md"
        manager = Manager(self.home)
        uid = manager.skills[0].id
        file.write_text("updated")
        with self.assertRaises(PermissionError):
            manager.read(uid, "SKILL.md", None)
        self.assertEqual(Manager(self.home).read(uid, "SKILL.md", None)["content"], "updated")

    def test_upgrade_legacy_schema_and_restore_original(self):
        ws = Workspace(self.work)
        ws.register("generic")
        with closing(sqlite3.connect(ws.events.path)) as db, db:
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("DROP TABLE events")
            db.execute("""CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL,
                agent TEXT, source TEXT, decision TEXT, reason TEXT, skill TEXT, score REAL,
                elapsed_ms REAL, query_chars INTEGER, bytes INTEGER, retrieval TEXT)""")
            db.execute("""INSERT INTO events VALUES
                (7,100,'generic','cli','none','no_match','',NULL,1.2,40,0,'lexical')""")
        self.command("upgrade", "--workspace", self.work, "--backup", self.archive)
        with closing(sqlite3.connect(ws.events.path)) as db, db:
            self.assertEqual(db.execute("SELECT id,provider FROM events").fetchall(), [(7, "")])
        target = self.base / "restored"
        self.command("restore", "--archive", self.archive, "--workspace", target)
        self.assertEqual(Workspace(target).events.page()["items"][0]["id"], 7)

    def test_wal_is_included_without_live_sidecars(self):
        ws = Workspace(self.work)
        with closing(sqlite3.connect(ws.events.path)) as db, db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
            db.execute("BEGIN")
            db.execute("SELECT COUNT(*) FROM events").fetchone()
            db.execute("PRAGMA wal_autocheckpoint=0")
            ws.events.add("generic", "cli", {"decision": "none"}, 1, "not stored")
            self.assertTrue(Path(str(ws.events.path) + "-wal").is_file())
            self.command("backup", "--workspace", self.work, "--out", self.archive)
        target = self.base / "restored"
        self.command("restore", "--archive", self.archive, "--workspace", target)
        self.assertEqual(Workspace(target).events.page()["total"], 1)
        with zipfile.ZipFile(self.archive) as archive:
            self.assertFalse(any(x.endswith(("-wal", "-shm")) for x in archive.namelist()))

    def test_unexpected_workspace_never_upgrades(self):
        ws = Workspace(self.work)
        with closing(sqlite3.connect(ws.file)) as db, db:
            db.execute("CREATE TABLE unrelated (k TEXT)")
            db.execute("DROP TABLE rules")
        self.command("upgrade", "--workspace", self.work, "--backup", self.archive, fails=True)
        self.assertFalse(self.archive.exists())

    def test_wrong_database_columns_fail_before_an_upgrade(self):
        ws = Workspace(self.work)
        with closing(sqlite3.connect(ws.events.path)) as db, db:
            db.execute("DROP TABLE events")
            db.execute("CREATE TABLE events (secret TEXT)")
        self.command("upgrade", "--workspace", self.work, "--backup", self.archive, fails=True)
        self.assertFalse(self.archive.exists())
        with closing(sqlite3.connect(ws.events.path)) as db:
            self.assertEqual([c[1] for c in db.execute("PRAGMA table_info(events)")], ["secret"])

    def test_extension_tables_are_preserved_without_machine_local_runtime_counters(self):
        ws = Workspace(self.work)
        path = self.work / "runtime-metrics.sqlite"
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE failures (hour, agent, reason, num)")
            db.execute("INSERT INTO failures VALUES (1, 'generic', 'error', 3)")
        for database in (ws.file, ws.events.path):
            with closing(sqlite3.connect(database)) as db, db:
                db.execute("CREATE TABLE fixture_records (num INTEGER)")
                db.execute("INSERT INTO fixture_records VALUES (7)")
        copy = self.base / "copy"
        self.command("migrate", "--workspace", self.work, "--out", copy)
        self.assertFalse((copy / path.name).exists())
        for database in (ws.file, ws.events.path):
            with closing(sqlite3.connect(copy / database.name)) as db:
                self.assertEqual(db.execute("SELECT num FROM fixture_records").fetchone(), (7,))
        (self.work / "events.sqlite-wal").symlink_to(self.base / "absent")
        self.command("backup", "--workspace", self.work, "--out", self.archive, fails=True)
        self.assertFalse(self.archive.exists())

    def test_installed_app_sends_correct_segment_scope(self):
        self.command("install", "--home", self.home)
        guide = self.guide() / "SKILL.md"
        guide.write_text(guide.read_text() + "\n\n## Plan\n" + "步骤说明\n" * 890)
        result = self.command("route", "--segmented", "demo", installed=True)
        self.assertEqual(result["decision"], "select")
        ref = result["section"]["reference"]
        proc = subprocess.run(
            [sys.executable, "-I", "-B", self.launcher, "section", ref, "2"],
            cwd=self.base,
            env=self.env,
            text=True,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[2/", proc.stdout)
        self.command("section", "--agent", "other", ref, "2", installed=True, fails=True)
