"""Update and recovery are deliberate, revision-bound and limited to one registered implementation."""

import json
import hashlib
import unittest

import test_variants
from skill_engine.console import Console
from skill_engine.sections import reference, read_section


class Updates(unittest.TestCase):
    post = test_variants.VariantTests.post
    setUp = test_variants.VariantTests.setUp
    fixture = test_variants.VariantTests.fixture
    register = test_variants.VariantTests.register
    query = "把 Grok Bot 助手导入到 OpenBot"

    def begin(self):
        self.register()
        self.guide = self.paths[0] / "SKILL.md"
        self.original = self.guide.read_bytes()
        self.versions = self.work / "versions"
        self.label = "迁移 Grok Bot"

    def route(self):
        return self.live.call("route", {"query": self.query, "read": True}, record=False)

    def record(self, **extra):
        result = self.post("source_health", agent="codex", **extra)
        self.assertEqual(len(result["items"]), 2)
        return next(i for i in result["items"] if i["label"] == self.label)

    def history(self):
        item = self.record()
        return self.post("source_history", agent="codex", id=item["id"], revision=item["revision"])[
            "versions"
        ]

    def preview(self, op, status=200, **extra):
        item = self.record()
        params = dict(agent="codex", id=item["id"], revision=item["revision"], op=op, **extra)
        return params, self.post("source_update_preview", status, **params)

    def apply(self, op, **extra):
        params, review = self.preview(op, **extra)
        self.assertTrue(self.post("source_update_save", **params, token=review["token"])["ok"])
        return review

    def test_bootstrap_approved_versions_and_health_scope(self):
        self.begin()
        self.assertTrue((self.versions / "history").is_dir())
        self.assertEqual(self.record()["status"], "healthy")
        self.assertEqual(self.post("source_health", agent="pi")["items"], [])
        self.assertEqual(len(self.history()), 1)
        self.assertEqual(len(list((self.versions / "objects").glob("*/SKILL.md"))), 2)
        for path in self.versions.rglob("*"):
            self.assertEqual(path.stat().st_mode & 0o077, 0)
            if path.is_file():
                self.assertTrue(path.name == "SKILL.md" or path.suffix == ".json")
                self.assertNotEqual(path.name, "ref.md")
        # Restarting the console must not approve a changed guide or duplicate a version.
        self.guide.write_bytes(self.original + b"\nnew content")
        Console(self.args)
        self.assertEqual(self.record()["status"], "changed")
        self.assertEqual(len(self.history()), 1)
        self.assertNotIn("new content", json.dumps(self.record()))

    def test_accept_diff_stale_preview_reject_rollback_and_no_mixed_resources(self):
        self.begin()
        first = self.route()
        ref = reference(first["id"], first["implementation"]["id"], first["document"])
        self.guide.write_bytes(self.original + b"\nSecond version")
        old = (self.work / "sources.toml").read_bytes()
        params, preview = self.preview("accept")
        self.assertIn("+Second version", preview["diff"])
        self.assertEqual((self.work / "sources.toml").read_bytes(), old)
        self.guide.write_bytes(self.original + b"\nThird version")
        self.post("source_update_save", 409, **params, token=preview["token"])
        self.apply("reject")
        self.assertEqual(self.record()["status"], "rejected")
        self.assertEqual(self.route()["decision"], "blocked")
        self.apply("accept")
        self.assertEqual(self.record()["status"], "healthy")
        self.assertIn("Third version", self.route()["document"]["content"])
        self.assertEqual(len(self.history()), 2)
        with self.assertRaises(PermissionError):
            read_section(ref, "1", home=self.home, workspace=self.work, project=self.home)
        self.apply("rollback", version=self.history()[-1]["id"])
        result = self.route()
        self.assertEqual(self.record()["status"], "snapshot")
        self.assertEqual(result["document"]["content"].encode(), self.original)
        self.assertEqual(self.guide.read_bytes(), self.original + b"\nThird version")
        self.assertNotEqual(result["implementation"]["id"], first["implementation"]["id"])
        with self.assertRaises(PermissionError):
            self.live.call("load", dict(name="openbot-export", file="ref.md", query=self.query))
        self.apply("accept")
        self.assertIn("Third version", self.route()["document"]["content"])
        self.assertEqual(len(self.history()), 2)

    def test_missing_recovery_does_not_override_policy_or_modified_snapshot(self):
        self.begin()
        original = self.history()[0]
        self.guide.unlink()
        self.assertEqual(self.record()["status"], "missing")
        self.apply("rollback", version=original["id"])
        self.assertEqual(self.route()["document"]["content"].encode(), self.original)
        self.apply("disable")
        self.assertEqual(self.record()["status"], "disabled")
        self.assertEqual(self.route()["decision"], "blocked")
        self.preview("rollback", 400, version=original["id"])
        self.apply("enable")
        self.assertEqual(self.route()["decision"], "select")
        self.live.workspace.change("codex", 0, changes={"openbot-export": "disabled"})
        self.assertEqual(self.route()["decision"], "blocked")
        self.live.workspace.change("codex", 1, changes={"openbot-export": "on_demand"})
        obj = self.versions / "objects" / hashlib.sha256(self.original).hexdigest() / "SKILL.md"
        obj.write_bytes(self.original + b"\nuntrusted edit")
        self.assertEqual(self.route()["decision"], "blocked")

    def test_update_must_keep_identity_and_scope(self):
        self.begin()
        for data in (
            self.original.replace(b"openbot-export", b"other"),
            self.original.replace(b"Grok Bot", b"Hermes Agent"),
            self.original.replace(b"name:", b"disable-model-invocation: true\nname:"),
        ):
            self.guide.write_bytes(data)
            self.preview("accept", 400)
        self.guide.write_bytes(self.original + b"\nok")
        p, a = self.preview("accept")
        self.post("source_update_save", 400, **dict(p, agent="pi"), token=a["token"])
        self.post("source_update_save", 400, **dict(p, path=str(self.paths[1])), token=a["token"])
        self.post("source_update_save", 409, **p, token="invalid")
        self.live.workspace.change("codex", 0, changes={"openbot-export": "disabled"})
        self.post("source_update_save", 409, **p, token=a["token"])
        self.assertEqual(len(self.history()), 1)

    def test_five_versions_and_deduplication(self):
        self.begin()
        for index in range(7):
            self.guide.write_bytes(self.original + f"\nrevision {index}".encode())
            self.apply("accept")
        self.assertEqual(len(self.history()), 5)
        self.assertEqual(len(list((self.versions / "objects").glob("*/SKILL.md"))), 6)
        self.assertEqual(self.history()[0]["sha256"], hashlib.sha256(self.guide.read_bytes()).hexdigest())
        self.assertNotIn("revision 6", json.dumps(self.history()))

    def test_path_migration_uses_rechecked_discovery_candidate(self):
        self.begin()
        nxt = self.paths[0].parent / "v2" / "grok-bot"
        nxt.parent.mkdir()
        self.paths[0].rename(nxt)
        self.assertEqual(self.record()["status"], "missing")
        item = self.record(scan=True)
        self.assertEqual(item["status"], "moved")
        self.assertEqual(len(item["candidates"]), 1)
        self.apply("relocate", candidate=item["candidates"][0]["id"])
        self.assertEqual([row["path"] for row in self.history() if row["active"]], [str(nxt)])
        self.assertEqual(self.route()["document"]["source"], str(nxt / "SKILL.md"))
        self.assertEqual(self.record()["status"], "healthy")

    def test_failed_history_or_registry_write_leaves_old_state(self):
        from unittest.mock import patch
        from skill_engine.source_editor import atomic_write

        self.begin()
        self.guide.write_bytes(self.original + b"\nnext")
        old = (self.work / "sources.toml").read_bytes()
        for mode in ("history", "sources.toml"):

            def fail(path, raw):
                if path.name == mode or path.parent.name == mode:
                    raise OSError("simulated failed write")
                return atomic_write(path, raw)

            params, preview = self.preview("accept")
            with patch("skill_engine.source_editor.atomic_write", fail):
                self.post("source_update_save", 409, **params, token=preview["token"])
            self.assertEqual((self.work / "sources.toml").read_bytes(), old)
            self.assertEqual(len(self.history()), 1)
            self.assertEqual(len(list((self.versions / "objects").glob("*/SKILL.md"))), 2)
            self.assertEqual(self.record()["status"], "changed")
        self.apply("accept")
        self.assertEqual(len(self.history()), 2)

    def test_broken_history_never_prevents_disabling_a_live_guide(self):
        self.begin()
        manifest = next(p for p in (self.versions / "history").glob("*.json") if self.label in p.read_text())
        manifest.write_bytes(b"not-json")
        self.assertEqual(self.record()["archive"], "invalid")
        self.apply("disable")
        self.assertEqual(self.route()["decision"], "blocked")
        self.assertEqual(manifest.read_bytes(), b"not-json")

    def test_failed_batch_registration_retains_no_private_bodies(self):
        from unittest.mock import patch
        from skill_engine.source_editor import atomic_write

        p = self.fixture()
        review = self.post("import_preview", **p)

        def fail(path, raw):
            if path.name == "sources.toml":
                raise OSError("simulated failed commit")
            atomic_write(path, raw)

        with patch("skill_engine.source_editor.atomic_write", fail):
            self.post("import_save", 400, **p, token=review["token"])
        self.assertFalse((self.work / "sources.toml").exists())
        self.assertEqual(list((self.work / "versions").rglob("SKILL.md")), [])
        self.assertEqual(list((self.work / "versions").rglob("*.json")), [])

    def test_read_uses_the_bytes_that_were_verified_even_during_a_transient_edit(self):
        from unittest.mock import patch
        from skill_engine.sources import read_markdown

        self.begin()

        def transient(*args, **kwargs):
            self.guide.write_bytes(self.original + b"\ntransient unapproved text")
            try:
                return read_markdown(*args, **kwargs)
            finally:
                self.guide.write_bytes(self.original)

        with patch("skill_engine.sources.read_markdown", transient):
            try:
                result = self.route()
            except (ValueError, PermissionError):
                result = {}
            self.assertNotIn("transient unapproved text", json.dumps(result))
        q = dict(name="openbot-export", query=self.query, lines="4:4")
        self.assertEqual(self.live.call("load", q)["document"]["content"], "# Export Grok Bot")
