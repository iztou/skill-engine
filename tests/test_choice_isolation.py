"""Exercise the cooperation API through real registrations in a disposable host."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

import test_variants
import test_versions
from skill_engine import cooperation
from skill_engine.service import Service
from skill_engine.workspace import Workspace


TASK = "请把助手迁移到 OpenBot"
GROK = "迁移 Grok Bot"
HERMES = "迁移 Hermes Agent"
SKILL = "openbot-export"


class ChoiceIsolation(unittest.TestCase):
    post = test_variants.VariantTests.post
    fixture = test_variants.VariantTests.fixture
    register = test_variants.VariantTests.register
    record = test_versions.Updates.record
    preview = test_versions.Updates.preview
    apply = test_versions.Updates.apply

    def setUp(self):
        self.enterContext(patch.dict(os.environ, SKILL_ENGINE_PROFILE="next"))
        test_variants.VariantTests.setUp(self)
        test_versions.Updates.begin(self)
        self.project = self.live.project = self.home / "project"
        self.project.mkdir()

    def client(self, *, agent="codex", home=None, work=None, project=None):
        service = Service(home or self.home, agent, workspace=Workspace(work or self.work))
        service.project = project or self.project
        return service

    def register_for(self, name, agent):
        scan = self.post("discover", agent=agent)
        ids = [i["id"] for i in scan["items"] if i["name"] == name]
        args = dict(agent=agent, revision=scan["revision"], dynamic=True, priority=0, ids=ids)
        review = self.post("import_preview", **args)
        self.post("import_save", **args, token=review["token"])

    def options(self, query=TASK):
        reply = cooperation.offer(self.live, query, can_choose=True, record=True)
        self.assertEqual(len(reply["groups"]), 1)
        group = reply["groups"][0]
        self.assertEqual((group["id"], group["decision"]), ("t1", "ambiguous"))
        items = group["candidates"]
        self.assertEqual(len(items), 2)
        self.assertEqual({c["skill"] for c in items}, {SKILL})
        self.assertEqual({c["mode"] for c in items}, {"on_demand"})
        self.assertTrue(all(c["reference"] and c["summary"] for c in items))
        refs = {c["label"]: c["reference"] for c in items}
        self.assertEqual(set(refs), {GROK, HERMES})
        self.assertNotEqual(refs[GROK], refs[HERMES])
        rendered = json.dumps(reply, ensure_ascii=False)
        for private in (query, "# Export Grok Bot", "# Export Hermes Agent"):
            self.assertNotIn(private, rendered)
        return refs

    def test_explicit_choice_binds_implementation_and_is_idempotent(self):
        refs = self.options()
        result = cooperation.choose(self.client(), refs[GROK], part="start", record=True)
        self.assertEqual((result["skill"], result["label"], result["mode"]), (SKILL, GROK, "on_demand"))
        self.assertIn("# Export Grok Bot", result["context"])
        self.assertNotIn("# Export Hermes Agent", result["context"])
        self.assertIn("parts", result)
        self.assertFalse(cooperation.choose(self.live, refs[GROK])["context"])
        with self.assertRaises(PermissionError):
            cooperation.choose(self.live, refs[HERMES])

    def test_decline_closes_every_alternative_in_the_group(self):
        refs = self.options()
        cooperation.decline(self.client(), refs[HERMES])
        for label, ref in refs.items():
            with self.subTest(label=label), self.assertRaises(PermissionError):
                cooperation.choose(self.live, ref)

    def test_unable_to_choose_skips_ambiguity_and_cannot_redeem_an_old_offer(self):
        ref = self.options()[GROK]
        answer = cooperation.offer(self.live, TASK, can_choose=False)
        self.assertFalse(answer["context"])
        self.assertFalse(any(c.get("reference") for g in answer["groups"] for c in g["candidates"]))
        with self.assertRaises(PermissionError):
            cooperation.choose(self.live, ref, can_choose=False)

    def test_agent_home_project_and_workspace_are_bound_independently(self):
        # Copy the entire registration and offer state. Empty directories could
        # otherwise pass this test just because the implementation was missing.
        self.register_for(SKILL, "pi")
        copy = Path(self.enterContext(TemporaryDirectory())).resolve() / "mirror"
        refs = self.options()
        shutil.copytree(self.home, copy)
        others = dict(
            agent=self.client(agent="pi"),
            home=self.client(home=copy),
            project=self.client(project=copy / self.project.name),
            workspace=self.client(work=copy / self.work.name),
        )
        for key, service in others.items():
            # The target must actually be available to this client independently.
            route = service.call("route", dict(query="把 Grok Bot 助手迁移到 OpenBot"), record=False)
            self.assertEqual(route["implementation"]["label"], GROK)
            with self.subTest(scope=key), self.assertRaises(PermissionError):
                cooperation.choose(service, refs[GROK])
            with self.subTest(decline=key), self.assertRaises(PermissionError):
                cooperation.decline(service, refs[HERMES])
        # None of the mismatched identities may consume the legitimate choice.
        self.assertIn("Grok Bot", cooperation.choose(self.live, refs[GROK])["context"])

    def test_current_allowlist_and_policy_override_a_previously_valid_choice(self):
        ref = self.options()[GROK]
        with self.assertRaises(PermissionError):
            cooperation.choose(self.live, ref, allow=("modeldial",))
        ref = self.options()[GROK]
        self.post("rules", agent="codex", revision=0, changes={SKILL: "disabled"})
        with self.assertRaises(PermissionError):
            cooperation.choose(self.live, ref)
        result = cooperation.offer(self.live, TASK, can_choose=True)
        self.assertFalse(result["context"])
        self.assertFalse(any(g["candidates"] for g in result["groups"]))

    def test_agent_pause_revokes_unredeemed_references(self):
        refs = self.options()
        self.post("toggle", agent="codex", revision=0, enabled=False)
        with self.assertRaises(PermissionError):
            cooperation.choose(self.live, refs[HERMES])

    def test_source_changed_after_offer_cannot_silently_switch_to_a_sibling(self):
        ref = self.options()[GROK]
        self.guide.write_bytes(self.original + b"\nreplacement guide")
        with self.assertRaises(PermissionError):
            cooperation.choose(self.live, ref)

    def test_same_name_and_label_do_not_authorize_a_newly_approved_version(self):
        ref = self.options()[GROK]
        self.guide.write_bytes(self.original + b"\nreplacement guide")
        self.apply("accept")
        with self.assertRaises(PermissionError):
            cooperation.choose(self.live, ref)
        fresh = self.options()[GROK]
        self.assertIn("replacement guide", cooperation.choose(self.live, fresh)["context"])

    def test_disabled_implementation_is_not_substituted_or_advertised(self):
        ref = self.options()[GROK]
        self.apply("disable")
        with self.assertRaises(PermissionError):
            cooperation.choose(self.live, ref)
        explicit = cooperation.offer(self.live, "把 Grok Bot 助手迁移到 OpenBot", can_choose=True)
        self.assertFalse(explicit["context"])
        self.assertFalse(any(g["candidates"] for g in explicit["groups"]))
        unresolved = cooperation.offer(self.live, TASK, can_choose=True)
        self.assertNotIn(GROK, [c["label"] for g in unresolved["groups"] for c in g["candidates"]])
        self.assertNotIn("# Export Hermes Agent", unresolved["context"])
        healthy = self.live.call("route", dict(query="把 Hermes Agent 导入到 OpenBot", read=True), record=False)
        self.assertIn("# Export Hermes Agent", healthy["document"]["content"])

    def test_choice_rechecks_required_capability_without_falling_back(self):
        name = "tencent-docs-sheet-generation"
        for app, marker in (("TencentDocs", "openpyxl 直写"), ("WorkBuddy", "sheet-agent")):
            folder = self.home / f"Applications/{app}.app/Contents/Resources/skills/sheet"
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(f"---\nname: {name}\n---\n{marker}")
        self.register_for(name, "codex")
        both = ["openpyxl", "sheet-agent"]

        def direct():
            reply = cooperation.offer(self.live, "腾讯文档生成工作簿", can_choose=True, capabilities=both)
            choices = reply["groups"][0]["candidates"]
            self.assertEqual(len(choices), 2)
            return next(c["reference"] for c in choices if c["label"] == "直接生成工作簿")

        ref = direct()
        with self.assertRaises(PermissionError):
            cooperation.choose(self.live, ref, capabilities=["sheet-agent"])
        active = cooperation.choose(self.live, direct(), capabilities=both)
        self.assertIn("openpyxl 直写", active["context"])
        self.assertNotIn("sheet-agent", active["context"])

    def race(self, labels):
        refs = self.options()
        clients = [self.client() for _ in labels]
        barrier = Barrier(len(labels), timeout=8)

        def attempt(client, label):
            barrier.wait()
            try:
                result = cooperation.choose(client, refs[label])
            except PermissionError:
                return (label, None)
            self.assertEqual(result["label"], label)
            return label, bool(result["context"])

        with ThreadPoolExecutor(max_workers=len(labels)) as pool:
            results = list(pool.map(attempt, clients, labels))
        self.assertEqual(sum(sent is True for _, sent in results), 1)
        winner = next(label for label, sent in results if sent)
        for label, sent in results:
            if label == winner:
                self.assertIsNotNone(sent)
            else:
                self.assertIsNone(sent)

    def test_concurrent_retries_deliver_only_once(self):
        self.race([GROK] * 6)

    def test_concurrent_competing_implementations_have_only_one_winner(self):
        self.race([GROK, HERMES] * 3)

    def test_no_raw_prompt_reference_or_body_is_added_to_persistent_state(self):
        # The existing approved snapshots are legitimate. Inspect only new or
        # changed state, without relying on the name or layout of a ledger.
        def files():
            return {p: p.read_bytes() for p in self.work.rglob("*") if p.is_file()}

        original = files()
        query = TASK + "，任务编号 PRIVATE-SYNTHETIC-739"
        refs = self.options(query)
        private = [
            query, "PRIVATE-SYNTHETIC-739", "# Export Grok Bot", "# Export Hermes Agent", *refs.values(),
        ]

        def verify():
            after = files()
            changes = [data for path, data in after.items() if data != original.get(path)]
            changes += [str(p.relative_to(self.work)).encode() for p in after.keys() - original.keys()]
            changes.append(json.dumps(self.post("records"), ensure_ascii=False).encode())
            for value in private:
                for data in changes:
                    self.assertFalse(value.encode() in data or json.dumps(value)[1:-1].encode() in data)

        verify()
        self.assertTrue(cooperation.choose(self.live, refs[GROK])["context"])
        verify()
        later = self.options(query + "-B")
        private.extend(later.values())
        cooperation.decline(self.live, later[HERMES])
        verify()
