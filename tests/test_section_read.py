"""The desktop reader must revalidate the policy and the exact guide every time."""
import re
import sqlite3
import unittest

import test_console
import test_variants
from skill_engine.desktop import route_text
from skill_engine.sections import body_of, outline, read_section, split_guide
from skill_engine.service import Service
from skill_engine.workspace import Workspace, WorkspaceView


class ReaderTests(unittest.TestCase):
    setUp = test_console.ConsoleTests.setUp
    post = test_variants.VariantTests.post
    fixture = test_variants.VariantTests.fixture

    def load(self, ref, part):
        return read_section(ref, part, home=self.home, workspace=self.work, project=self.home)

    def get_ref(self, query):
        got = route_text(self.live, query, str(self.home))
        ctx = got["hookSpecificOutput"]["additionalContext"]
        self.assertLessEqual(len(ctx.encode()), 6000)
        return re.search(r"engine section ([0-9a-f]{40}) N", ctx)[1]

    def managed(self):
        self.guide = self.home / "skills/modeldial/SKILL.md"
        self.guide.write_text("# Directions\n\n" + "Keep every line.  \n" * 680
                              + "## Final\n\nFinal verification.  \n")
        self.post("rules", agent="codex", revision=0, changes={"modeldial":"on_demand"})
        self.live = Service(self.home, "codex", workspace=Workspace(self.work))
        return self.get_ref("modeldial")

    def test_readonly_and_complete(self):
        token = self.managed()
        files = [self.config, self.home / "skills-manager.db", self.guide,
                 self.work / "console.sqlite", self.work / "events.sqlite"]
        before = [p.read_bytes() for p in files]
        pages = split_guide(self.guide.read_text())
        self.assertEqual(self.load(token, "index"), outline(pages))
        recovered = [self.load(token, str(i+1)).partition("\n")[2] for i in range(len(pages))]
        self.assertEqual("".join(recovered), self.guide.read_text())
        self.assertEqual([p.read_bytes() for p in files], before)
        db = WorkspaceView(self.work).db()
        self.addCleanup(db.close)
        with self.assertRaises(sqlite3.OperationalError):
            db.execute("DELETE FROM rules")
        # Reading cannot initialize missing state.
        with self.assertRaises(sqlite3.OperationalError):
            WorkspaceView(self.work/"missing").snapshot("codex")
        self.assertFalse((self.work/"missing").exists())

    def test_reject_stale_and_tampered_references(self):
        token = self.managed()
        for invalid in ("0", "-1", "index:0", "999999", "1:2", "index:9999",
                        "index:1:2", "1x", "1 2", "+1", "./SKILL.md", "1\n"):
            with self.subTest(part=invalid), self.assertRaises(ValueError):
                self.load(token, invalid)
        with self.assertRaises(ValueError):
            self.load(str(self.guide), "1")
        for pos in (0, 39):
            fake = token[:pos] + ("0" if token[pos] != "0" else "1") + token[pos+1:]
            with self.assertRaises(PermissionError):
                self.load(fake, "1")
        self.guide.write_text("# replacement")
        with self.assertRaises(PermissionError):
            self.load(token, "index")

    def test_resident_disabled_paused_and_removed(self):
        token = self.managed()
        for rev, mode in enumerate(("resident", "disabled", "inherit"), 1):
            self.post("rules", agent="codex", revision=rev, changes={"modeldial":mode})
            with self.assertRaises(PermissionError):
                self.load(token, "1")
        self.post("rules", agent="codex", revision=4, changes={"modeldial":"on_demand"})
        self.post("toggle", agent="codex", revision=5, enabled=False)
        with self.assertRaises(PermissionError):
            self.load(token, "index")
        self.post("toggle", agent="codex", revision=6, enabled=True)
        self.assertIn("Directions", self.load(token, "1"))
        with sqlite3.connect(self.home / "skills-manager.db") as db:
            db.execute("UPDATE skills SET enabled=0")
        db.close()
        with self.assertRaises(PermissionError):
            self.load(token, "1")

    def test_aliases_follow_the_pinned_source_only(self):
        self.fixture()
        for p in self.paths:
            file = p/"SKILL.md"
            file.write_text(file.read_text() + "\n" + "Fill this page.\n" * 600
                            + "## Result\n" + p.name)
        scan = self.post("discover", agent="codex")
        payload = dict(agent="codex", revision=scan["revision"], priority=0, dynamic=True,
                       ids=[i["id"] for i in scan["items"] if i["name"]=="openbot-export"])
        preview = self.post("import_preview", **payload)
        self.post("import_save", **payload, token=preview["token"])
        tokens = [self.get_ref(f"把 {name} 助手迁移到 OpenBot") for name in ("Grok Bot", "Hermes Agent")]
        self.assertNotEqual(tokens[0], tokens[1])
        for token, folder in zip(tokens, self.paths):
            pages = split_guide(body_of((folder/"SKILL.md").read_text()))
            self.assertTrue(self.load(token, str(len(pages))).endswith(folder.name))
        (self.paths[0]/"SKILL.md").write_text("# New content")
        with self.assertRaises(PermissionError):
            self.load(tokens[0], "1")

    def test_index_paging_advances(self):
        text = "".join(f"## Section {i} — 操作步骤\nDetails {i}\n" for i in range(640))
        pages = split_guide(text)
        first, seen = 1, []
        while True:
            piece = outline(pages, first)
            self.assertLessEqual(len(piece.encode()), 1000)
            seen.extend(int(n) for n in re.findall(r"(\d+) Section", piece))
            pointer = re.search(r"index:(\d+)$", piece)
            if not pointer:
                break
            self.assertGreater(int(pointer[1]), first)
            first = int(pointer[1])
        self.assertEqual(seen, list(range(1, 641)))
