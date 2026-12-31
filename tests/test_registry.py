"""Exercise source edits over the real console API using disposable local skills."""
from http.client import HTTPConnection
import json
from pathlib import Path
import tomllib
import unittest

import test_console
from skill_engine.service import Service
from skill_engine.workspace import Workspace


class RegistryTests(unittest.TestCase):
    def setUp(self):
        test_console.ConsoleTests.setUp(self)
        self.file = self.work / "sources.toml"
        self.live = Service(self.home, "generic", workspace=Workspace(self.work))
        self.first = self.source("First", 10)

    def source(self, label, priority):
        folder = self.home / "local skills" / label
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            f'---\nname: modeldial\nmetadata:\n  version: "2.0"\n---\nprivate guide {label}')
        return dict(name="modeldial", kind="external", provider=label, version="2.0",
                    path=str(folder), root=str(folder.parent), agents=["generic"], priority=priority)

    def post(self, endpoint, status=200, headers=None, **payload):
        conn = HTTPConnection(*self.server.server_address, timeout=5)
        try:
            conn.request("POST", "/api/" + endpoint, json.dumps(payload),
                         {"Authorization": self.auth, "Content-Type": "application/json", **(headers or {})})
            response = conn.getresponse()
            result = json.loads(response.read())
            self.assertEqual(status, response.status, result)
            return result
        finally:
            conn.close()

    def preview(self, op, entry=None, index=None):
        data = dict(op=op, revision=self.post("registry")["revision"])
        if entry is not None:
            data["entry"] = entry
        if index is not None:
            data["id"] = index
        preview = self.post("source_preview", **data)
        self.assertNotIn("private guide", json.dumps(preview))
        return dict(data, token=preview["token"]), preview

    def save(self, *args):
        change, preview = self.preview(*args)
        self.assertTrue(self.post("source_save", **change)["ok"])
        return preview

    def route(self):
        return self.live.call("route", dict(query="modeldial", read=True))

    def test_crud_live_reload_and_agent_scope(self):
        guide = Path(self.first["path"]) / "SKILL.md"
        files = (guide, self.home / "skills-manager.db", self.config)
        before = [p.read_bytes() for p in files]
        change, preview = self.preview("add", self.first)
        self.assertEqual(preview["entry"]["current_version"], "2.0")
        self.assertFalse(self.file.exists())
        self.assertTrue(self.post("source_save", **change)["ok"])
        self.assertEqual(self.file.stat().st_mode & 0o077, 0)
        self.assertIn("private guide First", self.route()["document"]["content"])
        self.assertEqual(self.post("debug", agent="pi", query="modeldial")["origin"]["kind"], "managed")
        renamed = 'Local "本地" \\ vendor'
        self.save("edit", dict(self.first, provider=renamed, agents=None), 0)
        self.assertEqual(self.post("debug", agent="pi", query="modeldial")["origin"]["provider"], renamed)
        self.assertEqual(self.post("debug", agent="codex", query="modeldial")["reason"], "codex_disabled")
        self.assertEqual(self.post("registry")["entries"][0]["provider"], renamed)
        self.save("delete", None, 0)
        self.assertEqual(self.post("registry")["entries"], [])
        self.assertEqual(self.route()["origin"]["kind"], "managed")
        self.assertEqual([p.read_bytes() for p in files], before)

    def test_priorities_and_tie_resolution(self):
        other = self.source("Other", 999)
        self.save("add", self.first)
        self.save("add", other)
        self.assertEqual(self.route()["origin"]["provider"], "Other")
        tied = self.save("edit", dict(other, priority=10), 1)
        self.assertTrue(tied["warnings"])
        self.assertEqual(self.route()["decision"], "blocked")
        self.save("edit", dict(other, priority=0), 1)
        self.assertEqual(self.route()["origin"]["provider"], "First")
        self.save("delete", None, 0)
        self.assertEqual(self.route()["origin"]["provider"], "Other")

    def test_project_scope_overrides_external_only_inside_root(self):
        self.save("add", self.first)
        project = dict(self.source("Repo", 0), kind="project")
        self.save("add", project)
        self.assertEqual(len(self.post("registry")["entries"]), 2)
        self.assertEqual(self.route()["origin"]["provider"], "First")
        self.live.project = Path(project["path"])
        self.assertEqual(self.route()["origin"]["provider"], "Repo")

    def test_token_bound_to_preview_and_stale_revision(self):
        change, _ = self.preview("add", self.first)
        self.post("source_save", 409, **dict(change, token="not-a-preview"))
        self.post("source_save", 409, **dict(change, entry=dict(self.first, agents=None)))
        self.assertFalse(self.file.exists())
        self.save("add", self.source("Second", 2))
        before = self.file.read_bytes()
        self.post("source_save", 409, **change)
        self.assertEqual(self.file.read_bytes(), before)

    def test_target_switch_requires_new_preview(self):
        other = self.source("Other", 20)
        current = self.home / "current"
        current.symlink_to(self.first["path"])
        change, preview = self.preview("add", dict(self.first, path=str(current)))
        self.assertEqual(preview["entry"]["resolved"], self.first["path"])
        current.unlink()
        current.symlink_to(other["path"])
        self.post("source_save", 409, **change)
        self.assertFalse(self.file.exists())

    def test_concurrent_file_edit_is_preserved(self):
        self.save("add", self.first)
        change, _ = self.preview("delete", None, 0)
        updated = self.file.read_text().replace("First", "Updated")
        self.file.write_text(updated)
        self.post("source_save", 409, **change)
        self.assertEqual(self.file.read_text(), updated)

    def test_validation_rejects_unsafe_sources_and_inputs(self):
        outside = self.home / "other"
        outside.mkdir()
        link = outside / "redirect"
        link.symlink_to(self.first["path"])
        revision = self.post("registry")["revision"]
        for bad in (dict(path="relative"), dict(root="/"), dict(name="different"),
                    dict(root=str(outside), path=str(link)), dict(kind="managed"),
                    dict(priority=-1), dict(priority=True), dict(priority=1000),
                    dict(agents=[]), dict(agents=["../client"])):
            with self.subTest(bad=bad):
                self.post("source_preview", 400, op="add", revision=revision, entry=dict(self.first, **bad))
        self.assertFalse(self.file.exists())

    def test_broken_entry_can_be_removed_without_deleting_files(self):
        self.save("add", self.first)
        guide = Path(self.first["path"]) / "SKILL.md"
        guide.write_text("---\nname: unrelated\n---\nnew file")
        row = self.post("registry")["entries"][0]
        self.assertFalse(row["valid"])
        self.assertTrue(row["error"])
        self.save("delete", None, 0)
        self.assertTrue(guide.read_text().endswith("new file"))
        self.assertEqual(self.route()["origin"]["kind"], "managed")

    def test_existing_preferences_and_builtin_switch_survive_other_edits(self):
        self.file.write_text(f'''ego_lite = false
[[sources]]
name = "modeldial"
kind = "external"
provider = "Legacy"
preferred = true
root = "{self.first["root"]}"
path = "{self.first["path"]}"
agents = ["generic"]
''')
        self.save("add", self.source("Other", 0))
        self.assertFalse(tomllib.loads(self.file.read_text())["ego_lite"])
        self.assertEqual(self.route()["origin"]["provider"], "Legacy")

    def test_backup_is_private_and_link_cannot_overwrite_another_file(self):
        self.save("add", self.first)
        original = self.file.read_bytes()
        backup = self.work / "sources.toml.bak"
        protected = self.config.read_bytes()
        backup.symlink_to(self.config)
        change, _ = self.preview("edit", dict(self.first, priority=45), 0)
        self.post("source_save", 400, **change)
        self.assertEqual(self.config.read_bytes(), protected)
        self.assertEqual(self.file.read_bytes(), original)
        backup.unlink()
        self.save("edit", dict(self.first, priority=45), 0)
        self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(backup.stat().st_mode & 0o077, 0)

    def test_save_requires_authorized_local_session(self):
        change, _ = self.preview("add", self.first)
        self.post("source_save", 401, {"Authorization": ""}, **change)
        self.post("source_save", 403, {"Origin": "https://example.invalid"}, **change)
        self.assertFalse(self.file.exists())
