"""Batch import through the local console with synthetic Agent and application roots."""
import json
import unittest

import test_console
from skill_engine.service import Service
from skill_engine.workspace import Workspace


class DiscoveryTests(unittest.TestCase):
    post = test_console.ConsoleTests.post

    def setUp(self):
        test_console.ConsoleTests.setUp(self)
        self.file = self.work / "sources.toml"
        self.live = Service(self.home, "generic", workspace=Workspace(self.work))
        self.first = self.skill(".claude/skills", "demo-a")
        self.second = self.skill("Applications/Foo.app/Contents/Resources/skills", "demo-b")

    def skill(self, root, name, text="private text"):
        folder = self.home / root / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            f'---\nname: {name}\nmetadata:\n  version: "1.2"\n---\n{text}\n')
        return folder

    def scan(self):
        return self.post("discover", agent="generic")

    def batch(self, scan):
        return dict(agent="generic", revision=scan["revision"], priority=21,
                    ids=[item["id"] for item in scan["items"] if item["name"] in ("demo-a", "demo-b")])

    def preview(self):
        batch = self.batch(self.scan())
        preview = self.post("import_preview", **batch)
        self.assertEqual({e["name"] for e in preview["entries"]}, {"demo-a", "demo-b"})
        self.assertNotIn("private text", json.dumps(preview))
        return dict(batch, token=preview["token"])

    def test_detect_agent_plugin_and_app_without_scanning_arbitrary_folders(self):
        self.skill(".codex/plugins/cache/vendor/plugin/1.2/skills", "demo-c")
        self.skill(".unlisted/skills", "demo-d")
        self.skill("Documents/private/skills", "unrelated")
        data = self.scan()
        kinds = {i["name"]: i["kind"] for i in data["items"]}
        self.assertEqual(kinds, {"demo-a": "agent", "demo-b": "app", "demo-c": "plugin", "demo-d": "agent"})
        self.assertNotIn("private text", json.dumps(data))
        self.assertFalse(self.file.exists())

    def test_aliases_and_identical_copies_merge(self):
        shared = self.home / ".agents/skills"
        shared.mkdir(parents=True)
        (shared / "demo-a").symlink_to(self.first)
        self.skill(".codex/skills", "demo-a")
        data = self.scan()
        self.assertEqual([i["name"] for i in data["items"]].count("demo-a"), 1)
        self.assertEqual(data["stats"]["merged"], 2)
        self.assertIn(str(shared / "demo-a"), json.dumps(data["items"]))

    def test_different_content_same_name_requires_choice(self):
        self.skill(".codex/skills", "demo-a", "other content")
        scan = self.scan()
        candidates = [i for i in scan["items"] if i["name"] == "demo-a"]
        self.assertEqual([i["status"] for i in candidates], ["review", "review"])
        batch = self.batch(scan)
        self.post("import_preview", 400, **batch)
        self.post("import_preview", **dict(batch, ids=[candidates[0]["id"]]))
        self.assertFalse(self.file.exists())

    def test_managed_and_invalid_are_not_importable(self):
        managed = self.home / "skills/modeldial"
        (managed / "SKILL.md").write_text("---\nname: modeldial\n---\nmanaged")
        (self.first.parent / "modeldial").symlink_to(managed)
        (self.first.parent / "broken").symlink_to(self.home / "missing")
        (self.skill(".codex/skills", "invalid") / "SKILL.md").write_text("no metadata")
        scan = self.scan()
        skipped = [i for i in scan["items"] if i["name"] not in ("demo-a", "demo-b")]
        self.assertIn("managed", {i["status"] for i in skipped})
        self.assertIn("invalid", {i["status"] for i in skipped})
        for item in skipped:
            self.assertNotIn(item["status"], ("ready", "review"))
            self.post("import_preview", 400, **dict(self.batch(scan), ids=[item["id"]]))
        self.assertFalse(self.file.exists())

    def test_save_once_hot_reload_and_scope(self):
        paths = [self.config, self.home / "skills-manager.db", self.first / "SKILL.md", self.second / "SKILL.md"]
        before = [p.read_bytes() for p in paths]
        change = self.preview()
        self.assertFalse(self.file.exists())
        self.assertEqual(self.post("import_save", **change)["count"], 2)
        for name in ("demo-a", "demo-b"):
            loaded = self.live.call("load", {"name": name})
            self.assertIn("private text", loaded["document"]["content"])
        self.assertEqual(len(self.post("skills", agent="pi")["items"]), 1)
        rows = self.post("registry")["entries"]
        self.assertEqual([(r["agents"], r["priority"]) for r in rows], [(["generic"], 21)] * 2)
        self.assertEqual([i["status"] for i in self.scan()["items"]], ["registered"] * 2)
        self.post("import_save", 409, **change)
        self.assertEqual(len(self.post("registry")["entries"]), 2)
        self.assertEqual([p.read_bytes() for p in paths], before)

    def test_invalid_selection_and_arbitrary_paths_rejected(self):
        scan = self.scan()
        batch = self.batch(scan)
        self.post("discover", 400, agent="generic", path=str(self.home))
        for bad in (dict(ids=[]), dict(ids=batch["ids"] * 2), dict(priority=True), dict(priority=1000),
                    dict(ids=["x"] * (scan["limit"] + 1)), dict(path=str(self.first))):
            with self.subTest(bad=bad):
                self.post("import_preview", 400, **dict(batch, **bad))
        self.assertFalse(self.file.exists())

    def test_confirmation_bound_to_preview(self):
        change = self.preview()
        for bad in (dict(token="fake"), dict(priority=22), dict(ids=change["ids"][:1]), dict(agent="pi")):
            with self.subTest(bad=bad):
                self.post("import_save", 409, **dict(change, **bad))
        self.assertFalse(self.file.exists())

    def test_one_changed_guide_prevents_entire_batch(self):
        change = self.preview()
        (self.second / "SKILL.md").write_text('---\nname: demo-b\nmetadata:\n  version: "1.2"\n---\nchanged\n')
        self.post("import_save", 409, **change)
        self.assertFalse(self.file.exists())

    def test_other_registry_changes_not_overwritten(self):
        change = self.preview()
        self.file.write_text("ego_lite = false\n")
        self.post("import_save", 409, **change)
        self.assertEqual(self.file.read_text(), "ego_lite = false\n")

    def test_authenticated_session_required(self):
        self.post("discover", 401, {"Authorization": ""}, agent="generic")
        change = self.preview()
        self.post("import_save", 403, {"Origin": "https://other.invalid"}, **change)
        self.assertFalse(self.file.exists())

    def test_same_guide_with_different_references_is_not_a_duplicate(self):
        other = self.skill(".codex/skills", "demo-a")
        for folder in [self.first, other]:
            (folder / "references").mkdir()
            (folder / "references/notes.md").write_text("shared example")
        self.assertEqual(self.scan()["stats"]["merged"], 1)
        (other / "references/notes.md").write_text("different content")
        rows = [i for i in self.scan()["items"] if i["name"] == "demo-a"]
        self.assertEqual([i["status"] for i in rows], ["review", "review"])

    def test_out_of_scope_link_is_not_followed(self):
        private = self.skill("Documents/private/skills", "not-discoverable")
        (self.first.parent / "unsafe-link").symlink_to(private)
        rows = self.scan()["items"]
        self.assertEqual([x["status"] for x in rows if x["name"] == "not-discoverable"], ["invalid"])

    def test_codex_switch_and_policy_disabled(self):
        self.config.write_text('[[skills.config]]\nname="demo-a"\nenabled=false\n')
        Workspace(self.work).change("codex", 0, changes={"demo-b": "disabled"})
        rows = self.post("discover", agent="codex")["items"]
        self.assertEqual([x["status"] for x in rows], ["blocked", "blocked"])
        self.assertEqual([x["status"] for x in self.scan()["items"]], ["ready", "ready"])
