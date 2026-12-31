"""Source resolution and live updates without touching user deployments."""
from contextlib import closing
import sqlite3
import unittest
from unittest.mock import patch

import test_engine
from skill_engine.events import Events
from skill_engine.service import Service
from skill_engine.workspace import Workspace
from skill_engine.resident import Runtime
from skill_engine.local_ipc import VERSION


class Sources(unittest.TestCase):
    update = test_engine.ManagerTests.update

    def setUp(self):
        test_engine.ManagerTests.setUp(self)
        self.work = Workspace(self.home / "work")
        self.work.register("codex")
        self.service = Service(self.home, "codex", workspace=self.work)
        self.registry = self.work.root / "sources.toml"
        self.vendor = self.home / "vendor"
        self.current = self.home / "current"
        self.live = self.vendor / "release1"
        self.write(self.live)
        self.current.symlink_to(self.live)
        self.link = self.home / ".agents/skills/modeldial"
        self.link.parent.mkdir(parents=True)
        self.rule = f'''[[sources]]
name="modeldial"
kind="external"
provider="Local App"
root="{self.vendor}"
path="{self.current}"
version="1.0"
'''
        self.registry.write_text(self.rule)

    def write(self, folder, name="modeldial", version="1.0"):
        folder.mkdir(exist_ok=True, parents=True)
        (folder / "SKILL.md").write_text(
            f'---\nname: {name}\ndescription: custom description\nmetadata:\n  version: "{version}"\n---\nguide {version}')

    def route(self):
        return self.service.call("route", dict(query="modeldial", read=True))

    def origin(self):
        return self.service.call("sources", dict(name="modeldial"))["items"][0]["origin"]

    def test_link_and_update(self):
        self.link.symlink_to(self.current)
        result = self.route()
        self.assertEqual(result["decision"], "resident")
        self.assertNotIn("document", result)
        self.assertEqual(len(result["matches"]), 1)
        self.assertEqual(result["matches"][0]["summary"], "custom description")
        self.assertEqual(result["id"], "uid")
        self.assertEqual([e["selected"] for e in self.origin()["entries"]], [False, True])
        self.assertFalse(self.origin()["changed"])
        new = self.vendor / "release2"
        self.write(new, version="1.1")
        self.current.unlink()
        self.current.symlink_to(new)
        self.assertTrue(self.origin()["changed"])
        self.assertEqual(self.route()["origin"]["version"], "1.1")
        self.assertIn("guide 1.1", self.service.call("load", {"name": "uid"})["document"]["content"])
        events = self.work.events.page()["items"]
        self.assertEqual([e["version"] for e in events], ["1.1", "1.0"])
        self.assertNotIn(str(self.home).encode(), self.work.events.path.read_bytes())

    def test_other_link_blocks_even_approved_registration(self):
        self.link.symlink_to(self.current)
        other = self.home / ".codex/skills/modeldial"
        other.parent.mkdir()
        other.symlink_to(self.base)
        self.assertEqual(self.route()["reason"], "collision")
        origin = self.origin()
        self.assertEqual(origin["kind"], "conflict")
        self.assertEqual(len(origin["links"]), 2)
        self.assertFalse(any(e["selected"] for e in origin["entries"]))
        with self.assertRaises(PermissionError):
            self.service.call("load", {"name": "uid"})

    def test_broken_and_escaping_pointer_never_fall_back(self):
        self.current.unlink()
        self.assertEqual(self.route()["decision"], "blocked")
        self.write(self.base)
        self.current.symlink_to(self.base)
        self.assertEqual(self.route()["decision"], "blocked")
        self.assertEqual(self.origin()["reason"], "untrusted_path")

    def test_identity_and_read_boundaries(self):
        self.write(self.live, name="unrelated")
        self.assertEqual(self.route()["decision"], "blocked")
        self.write(self.live)
        (self.live/"escape.md").symlink_to(self.doc)
        with self.assertRaises(ValueError):
            self.service.call("load", {"name":"uid", "file":"escape.md"})
        (self.live/"SKILL.md").unlink()
        (self.live/"SKILL.md").symlink_to(self.doc)
        self.assertEqual(self.route()["decision"], "blocked")

    def test_policy_precedence(self):
        for doc in [self.doc, self.live/"SKILL.md"]:
            self.config.write_text(f'[[skills.config]]\npath="{doc}"\nenabled=false')
            self.assertEqual(self.route()["reason"], "codex_disabled")
        self.work.change("codex", 0, changes={"modeldial":"on_demand"})
        self.assertIn("guide 1.0", self.route()["document"]["content"])
        self.work.change("codex", 1, changes={"modeldial":"disabled"})
        self.assertEqual(self.route()["reason"], "policy_disabled")
        self.update("UPDATE skills SET enabled=0")
        self.assertEqual(self.route()["reason"], "inactive_library")

    def test_project_in_scope_only(self):
        repo = self.home / "repo"
        self.write(repo/"guides", version="3")
        self.registry.write_text(self.rule + f'''[[sources]]
name="modeldial"
kind="project"
provider="Repo"
root="{repo}"
path="{repo}/guides"
agents=["codex"]
''')
        runtime = Runtime(self.service)
        msg = dict(v=VERSION, op="route", prompt="modeldial")
        self.assertIn("guide 3", runtime.dispatch(dict(msg, cwd=str(repo/"guides"))))
        self.assertIn("guide 1.0", runtime.dispatch(msg))
        self.assertIn("guide 1.0", runtime.dispatch(dict(msg, cwd=str(self.home))))
        svc = Service(self.home, "pi", workspace=self.work)
        svc.project = repo
        self.assertEqual(svc.call("load", {"name":"uid"})["origin"]["kind"], "external")

    def test_duplicate_same_tier(self):
        self.registry.write_text(self.rule * 2)
        self.assertEqual(self.origin()["reason"], "duplicate_name")
        self.assertEqual(self.route()["decision"], "blocked")

    def test_explicit_preference(self):
        second = self.vendor / "other"
        self.write(second, version="3")
        self.registry.write_text(self.rule + self.rule.replace(str(self.current), str(second))
                                 .replace("Local App", "Other") + "preferred=true\n")
        self.assertEqual(self.route()["origin"]["provider"], "Other")
        self.assertEqual(self.origin()["path"], str(second))

    def test_external_only(self):
        self.update("DELETE FROM skills")
        self.assertEqual(self.route()["id"], "source:modeldial")
        self.assertEqual(self.route()["origin"]["provider"], "Local App")
        self.assertEqual(self.service.call("doctor", {})["origins"], {"external": 1})

    def test_disallowed_registry(self):
        for bad in ['kind="unknown"', 'kind="project"\nunused=1']:
            self.registry.write_text(self.rule.replace('kind="external"', bad))
            with self.assertRaises(ValueError):
                self.route()
        self.registry.unlink()
        self.registry.symlink_to(self.doc)
        with self.assertRaises(ValueError):
            self.route()

    def test_ego_builtin_requires_exact_layout(self):
        folder = self.home / ".skills-manager"
        folder.mkdir()
        self.db.rename(folder/self.db.name)
        self.base.parent.rename(folder/"skills")
        pointer = self.home / ".local/share/ego/ego-skills"
        pointer.parent.mkdir(parents=True)
        valid = self.vendor/"0.6.6.28/Resources/ego-skills/ego-browser"
        self.write(valid, name="ego-browser", version="2.3.1")
        self.service.home = folder
        self.registry.unlink()
        with patch("skill_engine.sources.EGO_ROOT", self.vendor):
            pointer.symlink_to(valid)
            def run(q):
                return self.service.call("route", {"query":q})
            self.assertEqual(run("用浏览器打开网站并截图")["selected"], "ego-browser")
            self.assertEqual(run("不要用浏览器打开网站并截图")["decision"], "none")
            self.assertEqual(run("把“用浏览器打开网站并截图”翻译成英文")["decision"], "none")
            pointer.unlink()
            self.write(self.live, name="ego-browser", version="2.3.1")
            pointer.symlink_to(self.live)
            self.assertEqual(run("ego-browser")["decision"], "blocked")

    def test_existing_event_table(self):
        with closing(sqlite3.connect(self.work.events.path)) as db, db:
            for k in ("origin_kind", "version", "provider"):
                db.execute(f"ALTER TABLE events DROP COLUMN {k}")
            db.execute("""INSERT INTO events VALUES(1,1,'codex','desktop','resident','exact',
                          'modeldial',100,2,9,0,'hybrid')""")
        old = Events(self.work.root).page()["items"][0]
        self.assertEqual((old["skill"], old["version"]), ("modeldial", ""))
        self.route()
        self.assertEqual(self.work.events.page()["total"], 2)
