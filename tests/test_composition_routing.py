"""Only a published composition is invocable. No real user homes or agents."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from skill_engine.composition import folder, visibility
from skill_engine.composition_builder import build, digest, read_package
from skill_engine.manager import Manager
from skill_engine.retrieval import routing_profile
from skill_engine.sections import allowed_guides
from skill_engine.service import Service
from skill_engine.shortlist import describe, reauthorize
from skill_engine.workspace import Workspace


class CompositionRouting(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.home = root / ".skills-manager"
        self.home.mkdir()
        self.config = root / ".codex/config.toml"
        self.config.parent.mkdir()
        self.enterContext(patch.dict(os.environ, {"HOME": str(root), "CODEX_HOME": str(self.config.parent)}))
        self.members = {"ponytail-audit": "private-a", "ponytail-review": "private-r"}
        self.combo = "ponytail-quality"
        self.state = dict(name=self.combo, id="bundle", version="v1", members=self.members, active=True)
        self.visibility = self.enterContext(patch("skill_engine.composition.visibility", return_value=self.state))
        self.db = self.home / "skills-manager.db"
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executescript("""
            CREATE TABLE skills (id,name,description,central_path,enabled,status);
            CREATE TABLE skill_tags (skill_id,tag);
            CREATE TABLE skill_targets (skill_id,tool,target_path,mode,status);
            """)
            for name, uid in {**self.members, self.combo:"bundle", "ponytail":"main",
                              "code-reviewer":"regular", "rust-review":"rust"}.items():
                base = self.home / "skills" / name
                base.mkdir(parents=True)
                (base / "SKILL.md").write_text(f"---\nname: {name}\n---\n{uid} guide")
                db.execute("INSERT INTO skills VALUES (?,?,?,?,1,'ok')", (uid, name, name, str(base)))
        self.package = self.home / "skills" / self.combo
        (self.package / "references").mkdir()
        for label in ("audit", "review"):
            (self.package / "references" / f"{label}.md").write_text(f"published {label}")
        self.work = Workspace(root / "work")
        self.work.register("codex")
        self.service = Service(self.home, "codex", workspace=self.work)

    def route(self, query):
        return self.service.call("route", dict(query=query, read=True), record=False)

    def test_aliases_redirect_names_but_never_ids_or_stale_grants(self):
        self.visibility.return_value = None
        old = self.service.router()
        member = next(s for s in old.catalog.skills if s.name == "ponytail-audit")
        grant = describe(old, member, None).grant(1, 1)
        self.assertEqual(old.load(member.id)["document"]["content"].splitlines()[-1], "private-a guide")
        self.visibility.return_value = self.state
        with self.assertRaises(PermissionError):
            reauthorize(self.service, grant, None, None)
        with self.assertRaises(PermissionError):
            old.load(member.id)
        self.assertEqual(list(allowed_guides(self.service.router().state, name=member.name)), [])
        public = self.service.call("sources", {})["items"]
        self.assertEqual({r["id"] for r in public}, {"bundle", "regular", "main", "rust"})
        for name, uid in self.members.items():
            self.assertEqual(self.service.call("search", {"query":uid})["matches"], [])
            self.assertEqual(self.route(uid)["decision"], "blocked")
            with self.assertRaises(PermissionError):
                self.service.call("load", {"name":uid})
            with self.assertRaises(PermissionError):
                Manager(self.home).read(uid, "SKILL.md", None)
            alias = self.service.call("load", {"name":name})
            self.assertEqual(alias["name"], self.combo)
            self.assertIn("bundle guide", alias["document"]["content"])
            self.assertEqual([r["id"] for r in self.service.call("search", {"query":name})["matches"]],
                             ["bundle"])

    def test_explicit_scope_and_legacy_prompts_across_profiles(self):
        for profile in ("stable", "candidate", "next"):
            with routing_profile(profile):
                for scope, file, prompts in (
                    ("repository", "audit", ["$ponytail-audit", "/ponytail-audit", "帮我审查整个项目",
                                             "看看这个项目有哪些冗余代码", "audit the entire repository",
                                             "请用 ponytail-audit 检查这个代码库"]),
                    ("changes", "review", ["ponytail-review", "/ponytail-review", "Review 一下刚才的修改",
                                           "检查这个 PR", "检查上一次提交", "review this PR",
                                           "请从过度设计的角度审查这份 diff，找出可以用标准库替换的抽象。"])
                ):
                    for q in prompts:
                        with self.subTest(profile=profile, q=q):
                            selected = self.route(q)
                            self.assertEqual(selected.get("selected"), self.combo, selected)
                            self.assertEqual(selected["composition"],
                                             dict(mode=scope, file=f"references/{file}.md"))
                            self.assertIn("bundle guide", selected["document"]["content"])
                            loaded = self.service.call("load", {"name":self.combo,
                                                                "file":selected["composition"]["file"]})
                            self.assertEqual(loaded["document"]["content"], f"published {file}")
                self.assertEqual(self.route("帮我审查代码")["selected"], "code-reviewer")
                self.assertEqual(self.route("检查 Rust PR 的内存安全")["selected"], "rust-review")
                self.assertNotEqual(self.route("检查并修改这个文件").get("selected"), self.combo)
                self.assertNotEqual(self.route("检查项目版本").get("selected"), self.combo)
                self.assertNotEqual(self.route("不要调用 ponytail-audit").get("selected"), self.combo)
                self.assertNotEqual(self.route("将 ponytail-review 翻译成中文").get("selected"), self.combo)
                self.assertNotEqual(self.route("列出所有未提交更改").get("selected"), self.combo)

    def test_scope_narrowing_preserves_specialists_and_specific_review_requests(self):
        with routing_profile("next"):
            self.assertEqual(self.route("Review this Java calendar patch for daylight saving bugs.")["selected"],
                             "code-reviewer")
            scoped = self.route("评审这次提交时只关心简化，指出哪些抽象可以用内置功能替代。")
            self.assertEqual(scoped["composition"]["mode"], "changes")

    def test_cost_reviews_preserve_read_only_scope_and_plain_sorting(self):
        with routing_profile("stable"):
            for q in ("审一下这次 diff，有哪些东西写多了？", "这次提交多出来的复杂度，哪些依赖能删？",
                      "逐条列出这个补丁里能换成标准库的抽象，标明行号。"):
                with self.subTest(q=q):
                    self.assertEqual(self.route(q).get("composition", {}).get("mode"), "changes")
            self.assertEqual(self.route("帮我给仓库做一次过度设计审计，把冗余的封装按收益排个序。")
                             .get("composition", {}).get("mode"), "repository")
            for q in ("把审计清单按字母排个序。", "把这次提交的抽象换成标准库，直接修改。",
                      "把给仓库的过度设计审计报告按收益排个序。"):
                self.assertNotEqual(self.route(q).get("selected"), self.combo)

    def test_mentions_of_changes_and_reviews_are_not_requests_for_a_ponytail_pass(self):
        for p in ("stable", "candidate", "next"):
            with routing_profile(p):
                for q in ("Review this Java patch for time zone errors.",
                          "Change this routine, write a failing test, then simplify the calculation.",
                          "Give developers a tutorial on these changes, showing the fields to inspect.",
                          "请把通过评审的项目设计稿导出。",
                          "The reviewer on my PR says an import is redundant. Check that claim.",
                          "只给我项目评审会议议程。"):
                    with self.subTest(profile=p, q=q):
                        self.assertNotEqual(self.route(q).get("selected"), self.combo)

    def test_disabled_policy_and_switch_cannot_be_bypassed_via_alias_or_guide(self):
        for name in (*self.members, self.combo):
            with self.subTest(name=name):
                self.config.write_text(f'[[skills.config]]\nname="{name}"\nenabled=false\n')
                self.assertEqual(self.route("ponytail-review")["decision"], "blocked")
                with self.assertRaises(PermissionError):
                    self.service.call("load", {"name":"bundle", "file":"references/audit.md"})
                self.config.unlink()
                profile = self.home / "policy.toml"
                profile.write_text(f'[agents.codex]\n{name}="disabled"')
                self.assertEqual(Service(self.home, "codex", policy=profile).call(
                    "route", {"query":"ponytail-audit"})["decision"], "blocked")
        former = self.home.parent / ".agents/skills/ponytail-audit/SKILL.md"
        self.config.write_text(f'[[skills.config]]\npath="{former}"\nenabled=false\n')
        self.assertEqual(self.route(self.combo)["decision"], "blocked")

    def test_restore_invalid_and_replaced_members(self):
        self.state["active"] = False
        self.assertEqual(self.route("ponytail-audit")["id"], "private-a")
        self.assertEqual(self.route(self.combo)["decision"], "blocked")
        with self.assertRaises(PermissionError):
            self.service.call("load", {"name":"bundle"})
        self.state.update(active=True, invalid=True)
        for q in (*self.members, self.combo, "bundle", *self.members.values()):
            self.assertEqual(self.route(q)["decision"], "blocked")
        self.assertEqual(self.route("code-reviewer")["decision"], "select")
        self.state.pop("invalid")
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE skills SET id='replaced' WHERE id='private-a'")
        self.assertEqual(self.route("ponytail-audit")["decision"], "blocked")
        self.assertNotIn("replaced", {s.id for s in Manager(self.home).skills})

    def test_corrupt_state_quarantines_only_the_three_pilot_entries(self):
        self.visibility.side_effect = ValueError("Invalid state file")
        published = {s.name for s in Manager(self.home).skills}
        self.assertTrue({"rust-review", "code-reviewer", "ponytail"} <= published)
        self.assertFalse(published.intersection({*self.members, self.combo}))
        self.assertEqual(self.route("code-reviewer")["selected"], "code-reviewer")
        self.assertEqual(self.route("ponytail-audit")["decision"], "blocked")

    def test_archived_source_registry_cannot_reintroduce_member(self):
        vendor = self.home / "vendor"
        alt = vendor / "ponytail-audit"
        alt.mkdir(parents=True)
        (alt / "SKILL.md").write_text("---\nname: ponytail-audit\n---\nexternal guide")
        (self.work.root / "sources.toml").write_text(
            f'[[sources]]\nname="ponytail-audit"\nprovider="Other"\nkind="external"\n'
            f'root="{vendor}"\npath="{alt}"\n')
        self.assertEqual(self.route("ponytail-audit")["id"], "bundle")
        self.assertFalse(self.service.call("sources", {"name":"ponytail-audit"})["items"])

    def test_published_reference_update_invalidates_choices_and_section_references(self):
        self.visibility.side_effect = visibility
        path = folder(self.home) / "state.json"
        path.parent.mkdir(parents=True)
        sources = {name:self.home / "skills" / name for name in self.members}

        def publish():
            bundle = build(sources)
            for name, raw in bundle.items():
                (self.package / name).write_bytes(raw)
            path.write_text(json.dumps({**self.state, "schema":1, "version":digest(bundle)}))

        publish()
        router = self.service.router()
        skill = next(s for s in router.catalog.skills if s.name == self.combo)
        grant = describe(router, skill, None).grant(1, 1)
        previous = next(allowed_guides(router.state, name=self.combo))[0]
        original = sources["ponytail-review"] / "SKILL.md"
        original.write_text(original.read_text() + "\nnew instruction")
        reauthorize(self.service, grant, None, None)
        publish()
        with self.assertRaises(PermissionError):
            reauthorize(self.service, grant, None, None)
        with self.assertRaises(PermissionError):
            router.load(self.combo, file="references/review.md")
        current = next(allowed_guides(self.service.router().state, name=self.combo))[0]
        self.assertNotEqual(current, previous)

    def test_standalone_discovery_uses_the_published_tree_and_never_raw_member_ids(self):
        # A fresh process receives the real state file and the isolated HOME, no mock.
        path = folder(self.home) / "state.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({**self.state, "schema":1, "version":digest(read_package(self.package))}))
        entry = Path(__file__).resolve().parents[1] / "tools/composition_discovery.py"
        link = self.home.parent / ".agents/skills" / self.combo
        link.parent.mkdir(parents=True)
        link.symlink_to(self.package)

        def run(*argv, accepted=True):
            process = subprocess.run([sys.executable, "-B", str(entry), *argv], text=True,
                                     cwd=self.home.parent, capture_output=True, timeout=10)
            self.assertEqual(process.returncode, 0 if accepted else 1, process.stderr)
            self.assertNotIn("private-a guide", process.stdout)
            return json.loads(process.stdout if accepted else process.stderr)

        result = run("search", "ponytail-audit", "--read")
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["matches"][0]["visibility"], "shared")
        self.assertEqual(result["matches"][0]["composition"]["mode"], "repository")
        self.assertEqual(result["document"]["name"], self.combo)
        self.assertEqual(result["document"]["composition"]["file"], "references/audit.md")
        self.assertEqual(run("search", "ponytail-audit", "--missing-only")["count"], 0)
        self.assertIn("error", run("load", "private-a", accepted=False))
        self.assertIn("error", run("load", "ponytail-review", "--file", "references/audit.md", accepted=False))
        self.assertEqual(run("load", self.combo, "--file", "references/audit.md")["content"], "published audit")
        (self.package / "references/audit.md").write_text("not approved")
        self.assertIn("error", run("load", self.combo, "--file", "references/audit.md", accepted=False))
