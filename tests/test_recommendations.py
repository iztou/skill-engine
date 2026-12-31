"""End-to-end conflict recommendations over a disposable manager and workspace."""
import json
import unittest

import test_console
import test_discovery


class RecommendationTests(unittest.TestCase):
    post = test_console.ConsoleTests.post
    skill = test_discovery.DiscoveryTests.skill
    setUp = test_console.ConsoleTests.setUp

    def scan(self, agent="generic"):
        result = self.post("discover", agent=agent)
        stats = result["stats"]
        self.assertEqual(stats["unique"] + stats["merged"], stats["found"])
        self.assertEqual(stats["resolved_groups"] + stats["manual_groups"], stats["original_groups"])
        self.assertEqual(stats["recommended"] + stats["retained_groups"], stats["resolved_groups"])
        return result

    def plugin(self, version, vendor="studio", name="guide", body=None):
        folder = self.skill(f".claude/plugins/cache/{vendor}/tool/{version}/skills", name, body or version)
        (folder / "SKILL.md").write_text(f'---\nname: {name}\n---\n{body or version}')
        return folder

    def batch(self, scan, row):
        return dict(revision=scan["revision"], agent=scan["agent"], ids=[row["id"]], priority=10)

    def test_numeric_not_lexical_priority_and_override_warning(self):
        self.plugin("1.9.0")
        newer = self.plugin("1.10.0")
        result = self.scan()
        win, other = result["items"]
        self.assertEqual(win["path"], str(newer))
        self.assertEqual(win["status"], "recommended")
        self.assertEqual(win["decision"]["rule"], "version")
        self.assertEqual(other["status"], "alternative")
        preview = self.post("import_preview", **self.batch(result, other))
        self.assertIn("备选", "".join(preview["warnings"]))
        self.assertFalse((self.work/"sources.toml").exists())

    def test_different_publishers_or_unstable_release_no_choice(self):
        self.plugin("3.0.0")
        self.plugin("1.0.0", vendor="another")
        self.plugin("1.1", name="beta")
        self.plugin("2.0.0-rc.1", name="beta")
        self.assertEqual(self.scan()["stats"]["review"], 4)

    def test_same_version_divergent_or_downgraded_guide(self):
        a = self.plugin("1.0.0")
        b = self.plugin("2.0.0")
        for root, version in [(a,"2.0"), (b,"1.0")]:
            (root/"SKILL.md").write_text(f'---\nname: guide\nversion: {version}\n---\n{version}')
        self.assertEqual(self.scan()["stats"]["review"], 2)
        (b/"SKILL.md").write_text('---\nname: guide\nversion: 2.0\n---\nother')
        self.assertEqual(self.scan()["stats"]["review"], 2)

    def test_orphaned_release_is_not_recommended(self):
        self.plugin("1.0.0")
        path = self.plugin("2.0.0")
        (path.parent.parent/".orphaned_at").touch()
        self.assertEqual(self.scan()["stats"]["manual_groups"], 1)

    def test_manifest_identity_and_fresh_approval(self):
        first = self.plugin("1.0.0")
        second = self.skill(".cursor/plugins/local/tool/skills", "guide", "other")
        (second/"SKILL.md").write_text("---\nname: guide\n---\nother")
        def write(folder, version, author="Vendor"):
            path = folder.parent.parent/".codex-plugin"
            path.mkdir(exist_ok=True)
            (path/"plugin.json").write_text(json.dumps(dict(name="tool",version=version,
                author=dict(name=author),repository="https://example.invalid/vendor/tool")))
        write(first,"2.0")
        write(second,"1.0")
        result = self.scan("codex")
        self.assertEqual(result["items"][0]["decision"]["rule"],"manifest")
        payload = self.batch(result, result["items"][0])
        answer = self.post("import_preview", **payload)
        write(second,"3.0")
        self.post("import_save",409,**payload,token=answer["token"])
        write(second,"3.0","Someone else")
        self.assertEqual(self.scan("codex")["stats"]["review"],2)
        self.assertFalse((self.work/"sources.toml").exists())

    def test_direct_scope_and_system_are_distinct(self):
        self.skill(".codex/skills","direct","codex copy")
        self.skill(".claude/skills","direct","other")
        self.skill(".codex/skills/.system","native","built in")
        self.skill(".claude/skills","native","other")
        result = self.scan("codex")
        self.assertEqual(result["stats"]["retained_groups"],1)
        self.assertEqual(result["stats"]["recommended"],1)
        self.assertEqual(self.scan()["stats"]["review"],4)
        for row in result["items"]:
            if row["name"]=="native":
                self.assertEqual(row["status"],"retained")
                self.post("import_preview",400,**self.batch(result,row))

    def test_existing_managed_choice_not_replaced(self):
        self.plugin("9.0.0",name="modeldial")
        result = self.scan()
        row = result["items"][0]
        self.assertEqual(row["status"], "retained")
        self.assertEqual(row["decision"]["choice"], str(self.home/"skills/modeldial"))
        self.post("import_preview",400,**self.batch(result,row))

    def examples(self):
        app = "Applications/Open Design.app/Contents/Resources/open-design/"
        main = self.skill(app+"skills","template")
        sample = self.skill(app+"plugins/_official/examples","template")
        (sample/"open-design.json").write_text(json.dumps(
            {"$schema":"https://open-design.ai/schemas/plugin.v1.json","name":"example-template"}))
        return main,sample

    def test_fold_only_matching_packages_and_keep_alias_on_rescan(self):
        main,sample = self.examples()
        result=self.scan()
        self.assertEqual(result["stats"]["collapsed"],1)
        self.assertEqual(result["stats"]["original_review"],2)
        row=result["items"][0]
        self.assertEqual(row["path"],str(main))
        payload=self.batch(result,row)
        self.post("import_save",**payload,token=self.post("import_preview",**payload)["token"])
        again=self.scan()
        self.assertEqual(len(again["items"]),1)
        self.assertEqual(again["items"][0]["status"],"registered")
        self.assertEqual(len(again["items"][0]["aliases"]),2)
        self.assertTrue((sample/"SKILL.md").exists())

    def test_examples_with_other_assets_stay_separate(self):
        main,sample = self.examples()
        (sample/"notes.md").write_text("only in the sample")
        result=self.scan()
        self.assertEqual(result["stats"]["collapsed"],0)
        self.assertEqual(result["items"][0]["decision"]["choice"],str(main))
        with (sample/"SKILL.md").open("a") as stream:
            stream.write("changed instructions")
        self.assertEqual(self.scan()["stats"]["review"],2)

    def test_invalid_example_manifest_keeps_both(self):
        _,sample=self.examples()
        (sample/"open-design.json").write_text('{"name":"different"}')
        self.assertEqual(self.scan()["stats"]["manual_groups"],1)
