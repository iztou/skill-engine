import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from skill_engine import Router, Skill, State
from skill_engine.manager import Manager, MAX_BYTES
from skill_engine.policy import Policy


class Memory:
    skills = tuple(Skill(str(i), n) for i, n in enumerate(
        ("fact-checker", "modeldial", "using-git-worktrees", "rust-port", "rust-review",
         "skill-discovery", "invoice-export", "a", "b")
    ))

    def read(self, uid, file, lines):
        return {"content": "example " + uid}


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.router = Router(Memory())

    def test_custom_catalog(self):
        self.assertEqual(self.router.route("Please use invoice export here")["selected"], "invoice-export")
        self.assertEqual(self.router.load("$INVOICE-EXPORT")["document"]["content"], "example 6")

    def test_new_skill_phrase(self):
        query = "请给本月发票做批量导出"
        self.assertEqual(self.router.route(query)["decision"], "none")
        router = Router(Memory(), hints={"invoice-export": ["发票做批量导出"]})
        self.assertEqual(router.route(query)["selected"], "invoice-export")

    def test_quoted_task(self):
        self.assertEqual(self.router.route("把「Codex 今天稳不稳」翻译成英文")["decision"], "none")

    def test_metadata_only(self):
        self.assertNotIn("document", self.router.search("核实消息"))
        self.assertNotIn("document", self.router.route("核实消息"))
        self.assertIn("document", self.router.route("核实消息", read=True))

    def test_ambiguity_before_limit(self):
        r = self.router.route("核实消息并查模型排名", read=True, limit=1)
        self.assertEqual(r["decision"], "ambiguous")
        self.assertNotIn("document", r)

    def test_source_is_not_a_second_goal(self):
        r = self.router.route("Codex 最近稳不稳？给我带来源和时间的简短判断")
        self.assertEqual(r["selected"], "modeldial")

    def test_weak_or_unknown(self):
        for q in ("今晚吃什么", "export", "translate to English", "模型"):
            self.assertEqual(self.router.route(q, read=True)["decision"], "none")

    def test_exact_and_duplicate(self):
        m = Memory()
        m.skills += (Skill("42", "modeldial"),)
        self.assertEqual(Router(m).route("modeldial")["decision"], "ambiguous")
        self.assertEqual(Router(m).route("42")["selected"], "modeldial")
        with self.assertRaises(ValueError):
            Router(m).load("modeldial")

    def test_no_fallback(self):
        r = Router(Memory(), lambda s: State("disabled", "denied") if s.id == "1" else State())
        self.assertEqual(r.route("modeldial")["decision"], "blocked")
        self.assertEqual(r.search("modeldial")["matches"], [])
        with self.assertRaises(PermissionError):
            r.load("1")

    def test_no_recursion(self):
        self.assertEqual(self.router.route("skill-discovery")["decision"], "blocked")
        with self.assertRaises(PermissionError):
            self.router.load("5")

    def test_bad_input(self):
        for q in ("", "  $  ", "x" * 8193):
            with self.assertRaises(ValueError):
                self.router.route(q)


class ManagerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        env = patch.dict(os.environ, {"HOME": str(self.home), "CODEX_HOME": str(self.home / ".codex")})
        env.start()
        self.addCleanup(env.stop)
        self.base = self.home / "skills" / "modeldial"
        self.base.mkdir(parents=True)
        self.doc = self.base / "SKILL.md"
        self.doc.write_text("first\nsecond\nthird\n")
        self.config = self.home / ".codex/config.toml"
        self.config.parent.mkdir()
        self.policy = self.home / "policy.toml"
        self.db = self.home / "skills-manager.db"
        conn = sqlite3.connect(self.db)
        conn.executescript("""
        CREATE TABLE skills (id,name,description,central_path,enabled,status);
        CREATE TABLE skill_tags (skill_id,tag);
        CREATE TABLE skill_targets (skill_id,tool,target_path,mode,status);
        INSERT INTO skill_tags VALUES ('uid','radar');
        """)
        conn.execute("INSERT INTO skills VALUES ('uid','modeldial','test',?,1,'ok')", (str(self.base),))
        conn.commit()
        conn.close()

    def router(self, agent="generic", policy=None):
        m = Manager(self.home)
        return Router(m, Policy(m, agent, policy))

    def update(self, sql, params=()):
        db = sqlite3.connect(self.db)
        db.execute(sql, params)
        db.commit()
        db.close()

    def test_db_unchanged(self):
        original = self.db.read_bytes()
        self.assertEqual(self.router().search("radar")["matches"][0]["name"], "modeldial")
        self.assertEqual(self.router().load("uid")["document"]["bytes"], self.doc.stat().st_size)
        self.assertEqual(self.db.read_bytes(), original)

    def test_no_create(self):
        self.db.unlink()
        with self.assertRaises(sqlite3.OperationalError):
            self.router()
        self.assertFalse(self.db.exists())

    def test_live_updates(self):
        self.doc.write_text("updated")
        self.update("UPDATE skills SET description = 'freshlyupdated'")
        r = self.router()
        self.assertEqual(r.load("uid")["document"]["content"], "updated")
        self.assertEqual(r.search("freshlyupdated")["matches"][0]["summary"], "freshlyupdated")

    def test_inactive_source(self):
        self.update("UPDATE skills SET enabled = 0")
        self.policy.write_text('[agents.demo]\nmodeldial = "on_demand"')
        r = self.router("demo", self.policy)
        self.assertEqual(r.route("uid")["decision"], "blocked")
        with self.assertRaises(PermissionError):
            r.load("modeldial")

    def test_per_agent(self):
        self.policy.write_text('[agents.a]\nmodeldial="disabled"\n[agents.b]\nmodeldial="resident"')
        self.assertEqual(self.router("a", self.policy).search("uid")["matches"], [])
        r = self.router("b", self.policy).route("uid", read=True)
        self.assertEqual(r["decision"], "resident")
        self.assertNotIn("document", r)
        with self.assertRaises(ValueError):
            self.router("c", self.policy)

    def test_custom_target(self):
        link = self.home / "installed"
        link.symlink_to(self.base)
        self.update("INSERT INTO skill_targets VALUES ('uid','other',?,'symlink','ok')", (str(link),))
        self.assertEqual(self.router("other").route("uid")["decision"], "resident")
        self.assertEqual(self.router("different").route("uid")["decision"], "select")
        link.unlink()
        self.assertEqual(self.router("other").route("uid")["decision"], "blocked")

    def test_codex_and_shared(self):
        link = self.home / ".agents/skills/modeldial"
        link.parent.mkdir(parents=True)
        link.symlink_to(self.base)
        off = f'[[skills.config]]\npath="{link}/SKILL.md"\nenabled=false\n'
        self.config.write_text(off)
        self.assertEqual(self.router("codex").route("uid")["decision"], "blocked")
        self.assertEqual(self.router("pi").route("uid")["decision"], "resident")
        self.policy.write_text('[agents.codex]\nmodeldial = "on_demand"')
        self.assertIn("document", self.router("codex", self.policy).route("uid", read=True))
        self.config.write_text(off + '[[skills.config]]\nname="modeldial"\nenabled=true')
        self.assertEqual(self.router("codex").route("uid")["decision"], "resident")

    def test_malformed(self):
        self.config.write_text("[[skills.config]]\nenabled=")
        with self.assertRaises(PermissionError):
            self.router("codex").load("uid")
        self.assertEqual(self.router("pi").route("uid")["decision"], "select")
        self.policy.write_text('[agents.pi]\nmodeldial="disbaled"')
        with self.assertRaises(ValueError):
            self.router("pi", self.policy)

    def test_collision(self):
        (self.home / ".agents/skills/modeldial").mkdir(parents=True)
        self.assertEqual(self.router("dsh").route("uid")["reason"], "collision")

    def test_markdown_boundary(self):
        (self.home / "outside.md").write_text("outside")
        (self.base / "link.md").symlink_to(self.home / "outside.md")
        for name in ("link.md", "../outside.md", "/etc/passwd", "run.py", ".hidden.md"):
            with self.assertRaises(ValueError):
                self.router().load("uid", name)

    def test_external_base(self):
        self.update("UPDATE skills SET central_path=?", (str(self.home),))
        with self.assertRaises(PermissionError):
            self.router().load("uid")

    def test_references(self):
        (self.base / "references").mkdir()
        (self.base / "references/guide.md").write_text("first\nsecond\nthird")
        d = self.router().load("uid", "references/guide.md", "2:2")["document"]
        self.assertEqual(d["content"], "second\n")
        self.assertTrue(d["more"])
        for lines in ("3:2", "0:1", "4:6"):
            with self.assertRaises(ValueError):
                self.router().load("uid", lines=lines)
        self.doc.write_bytes(b"x" * (MAX_BYTES + 1))
        with self.assertRaises(ValueError):
            self.router().load("uid")

    def test_cli(self):
        cmd = [sys.executable, "-B", "-m", "skill_engine"]
        ok = subprocess.run(cmd + ["route", "-", "--read", "--home", str(self.home)],
                            capture_output=True, text=True, input="模型排名", check=True)
        self.assertEqual(json.loads(ok.stdout)["document"]["content"], self.doc.read_text())
        bad = subprocess.run(cmd + ["load", "nonexistent", "--home", str(self.home)],
                             capture_output=True, text=True)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("error", json.loads(bad.stderr))
        self.assertFalse(bad.stdout)
