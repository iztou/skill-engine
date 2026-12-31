import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from skill_engine.governance.provenance import candidates, confidence


def skill(name="widget", **values):
    return dict(dict(id=name, name=name, guide="", source_type="import", repo="", path="",
                     readable=True, branch="", revision="", assets=["SKILL.md"]), **values)


class Evidence(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def write(self, path, data):
        f = self.root / path
        f.parent.mkdir(exist_ok=True, parents=True)
        f.write_text(data if isinstance(data, str) else json.dumps(data))

    def test_no_implicit_search_and_lock_preserves_alias_and_branch(self):
        self.write("skills-lock.json", {"skills": {"widget": {"source": "org/box", "sourceType": "github",
                                                               "skillPath": "src/other/SKILL.md"}}})
        self.write(".agents/.skill-lock.json", {"skills": {"widget": {"source": "Org/Box", "branch": "stable",
                                                                      "skillPath": "src/other/SKILL.md"}}})
        row = skill()
        self.assertEqual(candidates([row])[row["id"]], [])
        result = candidates([row], evidence_home=self.root)[row["id"]]
        self.assertEqual({(a["repo"].lower(), a["path"], a["branch"]) for a in result},
                         {("org/box", "src/other", ""), ("org/box", "src/other", "stable")})
        self.assertEqual(result[0]["kind"], "lock")
        self.assertNotEqual(confidence(result, {"status": "missing"}), "confirmed")

    def test_ignore_unrelated_files_and_credential_urls(self):
        self.write("skills-lock.json", {"skills": {
            "widget": {"source": "https://private@github.com/org/a.git", "skillPath": "SKILL.md"}}})
        self.write(".agents/.skill-lock.json", {"skills": {
            "widget": {"source": "org/b", "skillPath": "../other/SKILL.md"}}})
        self.write("widget.preview", {"source": "org/guess"})
        self.assertFalse(candidates([skill()], evidence_home=self.root)["widget"])

    def test_git_binding_has_priority_over_old_lock(self):
        self.write("skills-lock.json", {"skills": {"widget": {"source": "x/old", "skillPath": "SKILL.md"}}})
        one, = candidates([skill(repo="x/new", path="abc", source_type="git")], evidence_home=self.root)["widget"]
        self.assertEqual(one["repo"], "x/new")
        self.assertEqual(one["kind"], "bound")

    def test_local_git_repository_and_marketplace_namespace(self):
        self.write(".claude/plugins/marketplaces/box/.git/config",
                   '[remote "origin"]\n  url = git@github.com:company/project.git\n')
        self.write(".claude/plugins/marketplaces/box/nested/skills/widget/SKILL.md", "---\nname: widget\n---\nhello")
        self.write(".claude/plugins/marketplaces/market/.claude-plugin/marketplace.json",
                   {"plugins": [{"name": "mylib", "source": {"source": "url", "url": "https://github.com/my/kit.git"}}]})
        result = candidates([skill(), skill("run", guide="Call mylib:plan")], evidence_home=self.root)
        self.assertEqual(result["widget"][0]["path"], "nested/skills/widget")
        self.assertEqual(result["widget"][0]["repo"], "company/project")
        self.assertEqual(result["run"][0]["repo"], "my/kit")
        self.assertEqual(result["run"][0]["kind"], "namespace")

    def test_family_is_only_a_clue_and_unrelated_links_are_skipped(self):
        result = candidates([skill("suite-help", guide="Full docs https://github.com/example/suite"),
                             skill("suite-code"), skill("lonely", guide="Sample https://github.com/user/repo")])
        self.assertEqual(result["suite-code"][0]["kind"], "family")
        self.assertEqual(result["suite-code"][0]["repo"], "example/suite")
        self.assertFalse(result["lonely"])
        self.assertEqual(confidence(result["suite-code"], {"status": "matched", "guide_equal": False}), "candidate")

    def test_sync_without_literal_repo_does_not_invent_a_remote(self):
        self.assertEqual(candidates([skill(sync="vendor/acme/skills/widget")])["widget"], [])
        result = candidates([skill(sync="Source: https://github.com/examples/widgets/tree/main/lib/widget")])
        self.assertEqual((result["widget"][0]["repo"], result["widget"][0]["path"]),
                         ("examples/widgets", "lib/widget"))

    def test_corrupt_lock_does_not_crash_or_mask_other_evidence(self):
        self.write(".agents/.skill-lock.json", "{")
        self.write("skills-lock.json", {"skills": {"widget": {"source": "org/repo", "skillPath": "SKILL.md"}}})
        warnings = []
        result = candidates([skill()], evidence_home=self.root, warnings=warnings)
        self.assertTrue(warnings)
        self.assertEqual(result["widget"][0]["path"], "")

    def test_ordinary_paths_are_not_plugin_references_or_sources(self):
        self.write(".claude/plugins/marketplaces/market/.claude-plugin/marketplace.json", {
            "plugins": [{"name": "data", "source": {"repo": "org/unused"}}]})
        row = skill(guide="Write data/records.json and read the data/report.md")
        self.assertEqual(candidates([row], evidence_home=self.root)["widget"], [])
        self.write("skills-lock.json", {"skills": {"widget": {"sourceType": [], "skillPath": "SKILL.md"}}})
        self.assertEqual(candidates([skill()], evidence_home=self.root)["widget"], [])

    def test_sync_precedes_checkout_and_explicit_frontmatter_is_a_clue(self):
        self.write(".claude/plugins/marketplaces/kit/.git/config", '[remote "origin"]\nurl=example/old')
        self.write(".claude/plugins/marketplaces/kit/skills/widget/SKILL.md", "body")
        first = skill(sync="Source https://github.com/another/new/tree/main/lib/widget")
        second = skill("next", guide="---\nname: next\nrepository: https://github.com/example/suite\n---\n")
        result = candidates([first, second], evidence_home=self.root)
        self.assertEqual(result["widget"][0]["kind"], "sync")
        self.assertEqual(result["next"][0]["repo"], "example/suite")

    def test_same_name_install_log_is_not_a_confirmed_binding(self):
        self.write("skills-lock.json", {"skills": {"widget": {"source": "org/box", "skillPath": "SKILL.md"}}})
        options = candidates([skill(id="one"), skill(id="two")], evidence_home=self.root)
        for value in options.values():
            self.assertNotEqual(confidence(value, {"status":"matched"}), "confirmed")
        self.assertNotEqual(confidence([{"kind":"lock","repo":"org/a"}],
                                       {"status":"matched","repo":"org/b","discovered":True}), "confirmed")

    def test_public_repo_search_requires_public_exact_name_and_sends_no_guide(self):
        from skill_engine.governance.provenance import public_repos
        from unittest.mock import patch
        import json
        data = [dict(full_name="org/ledger",private=False,fork=False),
                dict(full_name="priv/ledger", private=True, fork=False),
                dict(full_name="org/random", private=False, fork=False),
                dict(full_name="creds:pass@host/ledger", private=False, fork=False)]
        with patch("http.client.HTTPSConnection") as gateway:
            conn = gateway.return_value
            response = conn.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps({"items":data}).encode()
            self.assertEqual(public_repos("ledger"),["org/ledger"])
            self.assertEqual(gateway.call_args[0][0],"api.github.com")
            self.assertEqual(conn.request.call_args[0][0],"GET")
            self.assertIn("/search/repositories?",conn.request.call_args[0][1])
            conn.close.assert_called_once()
            gateway.reset_mock()
            self.assertEqual(public_repos("private/secret folder"),[])
            gateway.assert_not_called()
