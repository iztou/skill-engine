"""Exercise the negotiated API in a private, directory-backed host."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from skill_engine.service import Service
from skill_engine.workspace import Workspace


def library(home, **items):
    home.mkdir(parents=True, exist_ok=True)
    (home / "skill-engine.json").write_text(json.dumps(dict(
        schema=1, type="directory", library="skills", workspace="workspace"
    )))
    for name, body in items.items():
        folder = home / "skills" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: Purpose of {name} in /private/location/guide.md\n---\n{body}"
        )
    return home


def host(test):
    tmp = TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    root = Path(tmp.name).resolve()
    home = library(root / "home", **{
        "coating-check": "# Apply\nCOATING PRIVATE BODY\n\n# More\nRead later.",
        "foil-check": "# Second\nFOIL PRIVATE BODY",
        "veneer-check": "# Third\nVENEER PRIVATE BODY",
    })
    workspace = Workspace(root / "work")
    workspace.register("sample")
    return Service(home, "sample", workspace=workspace)


class Selection(TestCase):
    question = "Do I need coating-check or foil-check for these samples?"

    def setUp(self):
        from skill_engine import cooperation
        self.api = cooperation
        self.s = host(self)

    def ask(self, **kwargs):
        return self.api.offer(self.s, self.question, can_choose=True, **kwargs)

    def test_choice_not_search_and_only_active_option(self):
        reply = self.ask()
        self.assertEqual(reply["decision"], "ambiguous")
        items = reply["groups"][0]["candidates"]
        self.assertEqual({item["skill"] for item in items}, {"foil-check", "coating-check"})
        for private in ("PRIVATE BODY", "/private/", str(self.s.home), "veneer-check", self.question):
            self.assertNotIn(private, json.dumps(reply))
        self.assertEqual(len(items), 2)
        self.assertLessEqual(len(reply["context"].encode()), 6000)
        self.assertTrue(all(i["reference"] in reply["context"] for i in items))
        pick = self.api.choose(self.s, items[0]["reference"])
        self.assertIn("PRIVATE BODY", pick["context"])
        self.assertEqual(items[0]["skill"], pick["skill"])
        self.assertTrue(pick["parts"])
        self.assertEqual(self.api.choose(self.s, items[0]["reference"])["context"], "")
        self.assertEqual(self.s.workspace.events.page()["total"], 1)
        with self.assertRaises(PermissionError):
            self.api.choose(self.s, items[1]["reference"])
        for x in ("veneer-check", "../SKILL.md", "foil-check", "c2-"+"a"*40):
            with self.subTest(x=x), self.assertRaises(PermissionError):
                self.api.choose(self.s, x)

    def test_summary_and_unable_host_cannot_read_ambiguous_items(self):
        for options in ({}, {"can_choose":False}, {"mode":"summary", "can_choose":True}):
            r = self.api.offer(self.s, self.question, **options)
            self.assertFalse(r["context"])
            self.assertFalse(any(g["candidates"] for g in r["groups"]))
        result = self.api.offer(self.s, "foil-check", mode="summary", can_choose=True)
        self.assertIn("Purpose", result["context"])
        self.assertNotIn("PRIVATE BODY", result["context"])
        self.assertFalse(result["groups"][0]["candidates"][0].get("reference"))

    def test_allowlist_and_reauthorize_on_every_part(self):
        r = self.ask(allow=["coating-check"])
        self.assertNotIn("foil-check", json.dumps(r))
        candidate, = r["groups"][0]["candidates"]
        ref = candidate["reference"]
        for options in ({"allow":["veneer-check"]}, {"can_choose":False}, {}):
            with self.assertRaises(PermissionError):
                self.api.choose(self.s, ref, **options)
        original = self.api.choose(self.s, ref, allow=["coating-check"])
        self.assertIn("COATING PRIVATE BODY", original["context"])
        self.s.workspace.change("sample", 0, changes={"coating-check":"disabled"})
        with self.assertRaises(PermissionError):
            self.api.choose(self.s, ref, part="index", allow=["coating-check"])

    def test_never_follow_replaced_file_or_new_policy(self):
        entry = self.ask()["groups"][0]["candidates"][0]
        (self.s.home/"skills"/entry["skill"]/"SKILL.md").write_text("# Replacement")
        with self.assertRaises(PermissionError):
            self.api.choose(self.s, entry["reference"])
        self.s.workspace.change("sample", 0, enabled=False)
        reply = self.ask()
        self.assertFalse(reply["context"])
        self.assertEqual(reply["decision"], "blocked")

    def test_resident_is_not_automatically_loaded(self):
        self.s.workspace.change("sample", 0, changes={"coating-check":"resident"})
        r = self.api.offer(self.s, "coating-check", can_choose=True)
        self.assertEqual(r["decision"], "resident")
        self.assertEqual(r["context"], "")
        self.assertFalse(r["groups"][0]["candidates"][0].get("reference"))
        self.assertNotIn("COATING PRIVATE", json.dumps(self.ask()))

    def test_expiry_abandon_and_disable(self):
        a, b, c = [self.ask()["groups"][0]["candidates"][0]["reference"] for _ in range(3)]
        self.api.decline(self.s, a)
        with self.assertRaises(PermissionError):
            self.api.choose(self.s, a)
        with patch("time.time",return_value=10**11), self.assertRaises(PermissionError):
            self.api.choose(self.s, b)
        self.api.set_enabled(self.s.workspace, False)
        with self.assertRaises(PermissionError):
            self.api.choose(self.s, c)
        self.api.set_enabled(self.s.workspace, True)
        with self.assertRaises(PermissionError):
            self.api.choose(self.s, c)
        self.assertTrue(self.ask()["context"])

    def test_record_false_has_no_history_or_body_cache(self):
        entry = self.ask(record=False)["groups"][0]["candidates"][0]
        self.api.choose(self.s, entry["reference"], record=False)
        self.assertEqual(self.s.workspace.events.page()["total"], 0)
        for path in self.s.workspace.root.glob("*.sqlite*"):
            data = path.read_bytes()
            for value in (entry["reference"], self.question, "PRIVATE BODY"):
                self.assertNotIn(value.encode(), data)

    def test_unrecorded_followup_still_spends_credit_and_closes_siblings(self):
        first, other = self.ask()["groups"][0]["candidates"]
        before = self.s.workspace.events.page()
        selected = self.api.choose(self.s, first["reference"], record=False)
        self.assertTrue(selected["parts"])
        self.assertNotIn("receipt", selected)
        duplicate = self.api.choose(self.s, first["reference"])
        self.assertEqual((duplicate["status"], duplicate["remaining"]),
                         ("duplicate", 12_000 - selected["bytes"]))
        with self.assertRaises(PermissionError):
            self.api.choose(self.s, other["reference"])
        self.assertEqual(self.s.workspace.events.page(), before)

    def test_unrecorded_decline_and_denial_do_not_update_offer_history(self):
        first, other = self.ask()["groups"][0]["candidates"]
        denied = self.ask()["groups"][0]["candidates"][0]
        before = self.s.workspace.events.page()
        self.api.decline(self.s, first["reference"], record=False)
        with self.assertRaises(PermissionError):
            self.api.choose(self.s, other["reference"])
        self.s.workspace.change("sample", 0, changes={denied["skill"]: "disabled"})
        with self.assertRaises(PermissionError):
            self.api.choose(self.s, denied["reference"], record=False)
        self.assertEqual(self.s.workspace.events.page(), before)

    def test_successful_partial_choice_marks_the_group_budget_limited(self):
        body = "\n".join(f"# Part {i}\n" + "材" * 580 for i in range(8))
        library(self.s.home, **{"coating-check": body})
        options = self.ask()["groups"][0]["candidates"]
        ref = next(c["reference"] for c in options if c["skill"] == "coating-check")
        result = self.api.choose(self.s, ref)
        self.assertTrue(result["parts"])
        self.assertLess(len(result["parts"]), result["part_count"])
        self.assertTrue(self.s.workspace.events.page()["items"][0]["cooperation"]["groups"][0]["limited"])
        self.assertEqual(self.s.workspace.events.stats()["cooperation"]["budget_limited"], 1)

    def test_issued_read_and_verified_receipt_are_separate(self):
        reply = self.ask()
        first = self.s.workspace.events.page()["items"][0]["cooperation"]
        self.assertEqual(first["summary_bytes"], reply["bytes"])
        self.assertEqual(first["selected"], 0)
        option = reply["groups"][0]["candidates"][0]
        result = self.api.choose(self.s, option["reference"])
        actual = len(result["context"].encode())
        self.assertEqual(actual, result["bytes"])
        after = self.s.workspace.events.page()["items"][0]["cooperation"]
        self.assertEqual((after["selected"], after["returned_bytes"], after["verified_bytes"]),
                         (1, actual, 0))
        from skill_engine.choice_usage import confirm_read
        path = self.s.workspace.events.path
        self.assertFalse(confirm_read(path, result["receipt"], "x" * actual))
        self.assertTrue(confirm_read(path, result["receipt"], result["context"]))
        self.assertFalse(confirm_read(path, result["receipt"], result["context"]))
        totals = self.s.workspace.events.stats()["cooperation"]
        self.assertEqual((totals["requests"], totals["returned_bytes"], totals["verified_bytes"]),
                         (1, 0, actual))
        self.assertNotIn(result["receipt"], json.dumps(totals))
