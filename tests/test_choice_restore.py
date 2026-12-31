"""Only the workspace switch survives transfer. All credentials are disposable."""
from contextlib import closing
from unittest import TestCase
from zipfile import ZipFile

from skill_engine import choice_store as store
from skill_engine.negotiation import Gateway
from skill_engine.portable_archive import backup, migrate, restore
from skill_engine.service import Service
from skill_engine.workspace import Workspace, WorkspaceView
from test_cooperation import host


class ChoiceRestore(TestCase):
    def setUp(self):
        self.service = host(self)
        self.service.project = self.service.home
        self.work = self.service.workspace
        self.base = self.work.root.parent
        self.archive = self.base / "state.zip"
        self.target = self.base / "copy"

    def fresh(self):
        self.assertFalse((self.target / "choices.sqlite").exists())
        service = Service(self.service.home, "sample", workspace=Workspace(self.target))
        service.project = self.service.project
        return Gateway(service)

    def issue(self, gateway):
        sample = gateway.call("probe", {})["reference"]
        proof = gateway.call("choose", {"reference": sample})["proof"]
        result = gateway.call("offer", {"query": "Select coating-check or foil-check.", "proof": proof})
        ref = result["groups"][0]["candidates"][0]["reference"]
        return gateway.call("probe", {})["reference"], proof, ref

    def rejected(self, gateway, credentials):
        sample, proof, ref = credentials
        self.assertFalse(gateway.ready(proof))
        for token in (sample, ref):
            with self.assertRaises(PermissionError):
                gateway.call("choose", {"reference": token})

    def blocked(self, gateway):
        result = gateway.call("offer", {"query": "foil-check"})
        self.assertEqual((result["decision"], result["reason"], result["context"]),
                         ("blocked", "protocol_disabled", ""))
        with self.assertRaises(PermissionError):
            gateway.call("probe", {})
        self.assertFalse(gateway.ready("q2-" + "0" * 48))
        legacy = gateway.service.call("route", {"query": "foil-check", "read": True}, record=False)
        self.assertIn("FOIL PRIVATE BODY", legacy["document"]["content"])

    def test_restore_blocks_the_first_offer_and_resume_does_not_revive_credentials(self):
        original = Gateway(self.service)
        old = self.issue(original)
        store.set_enabled(WorkspaceView(self.work.root), False)
        backup(self.work.root, self.archive)
        restore(self.archive, self.target)
        copy = self.fresh()
        self.blocked(copy)
        self.blocked(original)
        for gateway in (copy, original):
            store.set_enabled(gateway.service.workspace, True)
            self.rejected(gateway, old)
            self.assertTrue(self.issue(gateway)[2])

    def test_migration_blocks_probe_first_and_preserves_the_original(self):
        store.set_enabled(self.work, False)
        migrate(self.work.root, self.target)
        copy = self.fresh()
        with self.assertRaises(PermissionError):
            copy.call("probe", {})
        self.blocked(copy)
        store.set_enabled(WorkspaceView(self.target), True)
        self.assertTrue(self.issue(copy)[2])
        self.blocked(Gateway(self.service))

    def test_pause_before_first_agent_registration(self):
        self.target.mkdir()
        store.set_enabled(WorkspaceView(self.target), False)
        workspace = Workspace(self.target)
        workspace.register("sample")
        service = Service(self.service.home, "sample", workspace=workspace)
        service.project = self.service.project
        self.blocked(Gateway(service))

    def test_empty_transient_file_still_obeys_persistent_policy(self):
        store.set_enabled(self.work, False)
        # Simulate interruption after creating the private file but before schema creation.
        (self.work.root / "choices.sqlite").write_bytes(b"")
        gateway = Gateway(self.service)
        self.assertFalse(gateway.ready("q2-" + "0" * 48))
        self.blocked(gateway)

    def test_legacy_policy_defaults_to_enabled_without_exporting_live_grants(self):
        before = self.work.file.read_bytes()
        old = self.issue(Gateway(self.service))
        self.assertEqual(self.work.file.read_bytes(), before)
        backup(self.work.root, self.archive)
        with ZipFile(self.archive) as archive:
            self.assertNotIn("choices.sqlite", archive.namelist())
            for name in archive.namelist():
                data = archive.read(name)
                for token in old:
                    self.assertNotIn(token.encode(), data)
                    self.assertNotIn(store.digest(token).encode(), data)
        restore(self.archive, self.target)
        copy = self.fresh()
        self.assertTrue(store.enabled(copy.service.workspace))
        self.assertTrue(self.issue(copy)[2])
        self.rejected(copy, old)

    def test_ordinary_probes_and_reads_do_not_reserve_console_writes(self):
        gateway = Gateway(self.service)
        store.set_enabled(self.work, True)
        with closing(self.work.db()) as guard:
            guard.execute("BEGIN IMMEDIATE")
            _, _, ref = self.issue(gateway)
            self.assertIn("PRIVATE BODY", gateway.call("choose", {"reference": ref})["context"])

    def test_policy_updates_reject_linked_console_databases(self):
        original = self.work.file.rename(self.base / "original.sqlite")
        before = original.read_bytes()
        self.work.file.symlink_to(original)
        with self.assertRaises(PermissionError):
            store.set_enabled(self.work, False)
        self.assertEqual(original.read_bytes(), before)
