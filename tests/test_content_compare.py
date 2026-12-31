"""Exercise the content pass via the console API, using only synthetic trees."""
import json
import unittest

import test_console
import test_discovery
import test_recommendations


CATALOG = """# Widget
## What it does
Create illustrated navigation layouts.
## Source
Example
## How to use
This catalogue entry advertises the skill in OpenDesign. Please install the upstream bundle."""
WORKFLOW = """# Widget
## Setup
Create illustrated navigation layouts with the drawing tool.
## Export
Write the output to disk."""
APP = "Applications/Open Design.app/Contents/Resources/open-design/"


class ContentTests(unittest.TestCase):
    setUp = test_console.ConsoleTests.setUp
    post = test_console.ConsoleTests.post
    skill = test_discovery.DiscoveryTests.skill
    examples = test_recommendations.RecommendationTests.examples
    scan = test_recommendations.RecommendationTests.scan
    batch = test_recommendations.RecommendationTests.batch

    def replace(self, root, text, extra=""):
        (root/"SKILL.md").write_text(f"---\nname: {root.name}\n{extra}---\n{text}\n")

    def catalog(self):
        self.skill(APP+"skills", "widget", CATALOG)
        return self.skill(".claude/skills", "widget", WORKFLOW)

    def test_catalog_requires_unique_implementation_and_topic(self):
        impl = self.catalog()
        result = self.scan()
        self.assertEqual(result["stats"]["content_recommended"], 1)
        self.assertEqual(result["items"][0]["path"], str(impl))
        self.assertEqual(result["items"][0]["decision"]["rule"], "content_workflow")
        self.replace(impl, "## Guide\nCook vegetables\n## Serve\nServe hot")
        self.assertEqual(self.scan()["stats"]["review"], 2)
        self.replace(impl, WORKFLOW)
        self.skill(".codex/skills", "widget", WORKFLOW+" alternate tool")
        self.assertEqual(self.scan()["stats"]["review"], 3)

    def test_explicit_manual_trigger_overrides_catalog(self):
        impl = self.catalog()
        self.replace(impl, WORKFLOW, 'disable-model-invocation: true\n')
        result = self.scan()
        self.assertEqual(result["stats"]["review"], 2)
        self.assertEqual(result["items"][0]["decision"]["analysis"]["category"], "调用限制")

    def test_incomplete_or_linked_scripts_never_win(self):
        impl = self.catalog()
        self.replace(impl, WORKFLOW+"\n## Last step\nUse this command\nRun scripts/run.py")
        self.assertEqual(self.scan()["stats"]["review"],2)
        (impl/"scripts").symlink_to(self.home, target_is_directory=True)
        result = self.scan()
        self.assertEqual(result["stats"]["review"],2)
        self.assertIn("配套文件未核实",result["items"][0]["reason"] + result["items"][0]["decision"]["analysis"]["category"])

    def test_cached_confirmation_invalidated_by_missing_script(self):
        main, other = self.examples()
        self.replace(main, WORKFLOW+"\n## Last step\nUse this command\nRun scripts/run.py")
        self.replace(other, WORKFLOW+"\n## Last step\nUse this command\nStart scripts/run.py")
        (main/"scripts").mkdir()
        script = main/"scripts/run.py"
        script.write_text("raise RuntimeError('do not execute this')")
        result = self.scan()
        self.assertEqual(result["items"][0]["decision"]["rule"], "content_scripts")
        batch = self.batch(result,result["items"][0])
        proof = self.post("import_preview",**batch)
        script.unlink()
        self.post("import_save",409,**batch,token=proof["token"])
        self.assertEqual(self.scan()["stats"]["review"], 2)
        self.assertFalse((self.work/"sources.toml").exists())

    def test_display_metadata_not_executable_metadata(self):
        a,b = self.examples()
        self.replace(a,WORKFLOW,"description: |\n  First line\n  Second line\n")
        self.replace(b,WORKFLOW,"description: Demo\n")
        result = self.scan()
        self.assertEqual(len(result["items"]),2)
        self.assertEqual(result["items"][0]["decision"]["rule"], "content_body")
        profiles = [x["profile"] for x in result["items"][0]["decision"]["options"]]
        self.assertEqual({p["cluster"] for p in profiles},{1})
        self.assertIn("First line Second line",[p["summary"] for p in profiles])
        self.replace(b,WORKFLOW,"allowed-tools: Bash\n")
        self.assertEqual(self.scan()["stats"]["review"],2)

    def test_wrap_is_allowed_only_outside_code(self):
        a,b = self.examples()
        self.replace(a,"First line\nand next")
        self.replace(b,"First line and next")
        self.assertEqual(self.scan()["items"][0]["decision"]["rule"],"content_wrap")
        self.replace(a,"```\nFirst line\nand next\n```")
        self.replace(b,"```\nFirst line and next\n```")
        self.assertEqual(self.scan()["stats"]["review"],2)

    def test_adapter_is_agent_specific(self):
        base = ".claude/plugins/cache/vendor/guide/1.0/"
        self.skill(base+"skills","guide",WORKFLOW)
        self.skill(base+".codex/skills","guide",WORKFLOW+"\nUse .codex/skills/guide/tool")
        self.assertEqual(self.scan("codex")["items"][0]["decision"]["rule"],"content_adapter")
        self.assertEqual(self.scan("pi")["stats"]["review"],2)

    def test_codex_runtime_requires_both_manifest_and_contract(self):
        root = ".codex/plugins/cache/openai-primary-runtime/topic/1.2.3/"
        local = self.skill(root+"skills","topic",WORKFLOW)
        self.skill(".claude/skills","topic","Another version")
        directory = local.parents[1]/".codex-plugin"
        directory.mkdir()
        (directory/"plugin.json").write_text(json.dumps(dict(
            name="topic",version="1.2.3",author={"name":"OpenAI"},description="In Codex")))
        self.assertEqual(self.scan("codex")["stats"]["review"],2)
        self.replace(local,WORKFLOW+"\nUse :codex-file-citation")
        self.assertEqual(self.scan("codex")["items"][0]["decision"]["rule"],"content_runtime")
        self.assertEqual(self.scan("generic")["stats"]["review"],2)
        (local.parents[1]/".orphaned_at").touch()
        self.assertEqual(self.scan("codex")["stats"]["review"],2)

    def test_host_integration_must_preserve_existing_steps(self):
        main, other = self.examples()
        extra = "## Host integration contract (REQUIRED)\nOpenDesign viewer toolbar via postMessage.\n"
        self.replace(main, WORKFLOW.replace("## Export", extra+"## Export"))
        self.replace(other, WORKFLOW)
        self.assertEqual(self.scan()["items"][0]["decision"]["rule"], "content_host")
        self.replace(other, WORKFLOW+"\nConfirm before sending.")
        self.assertEqual(self.scan()["stats"]["review"],2)

    def test_topic_mentions_cannot_decide_a_winner(self):
        self.skill(".claude/skills","sample","## Run\nUse Playwright\n## End\nDone")
        self.skill(".codex/skills","sample","## Use MCP\nFollow MCP workflow\n## Output\nDone")
        scan = self.scan()
        d = scan["items"][0]["decision"]
        self.assertFalse(d["choice"])
        self.assertEqual({tuple(x["profile"]["mentions"]) for x in d["options"]},{("Playwright",),("MCP",)})
        self.assertNotIn("Follow MCP workflow",json.dumps(scan))
