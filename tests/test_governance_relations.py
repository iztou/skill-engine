"""Synthetic libraries. No host configuration, network or model downloads."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from skill_engine.governance import dependencies, overlap


def item(name, guide, desc="", **extra):
    return dict(dict(id=f"id-{name}", name=name, guide=guide, description=desc,
                     assets=["SKILL.md"], hash="", readable=True, base=None,
                     repo="", path=""), **extra)


def analyze(*rows, semantic=None):
    return overlap.analyze(rows, dependencies.analyze(rows), semantic=semantic)


class Dependencies(unittest.TestCase):
    def test_cli_availability_unknown_but_command_arguments_are_not_recorded(self):
        row = item("publish", "Use Orchid CLI for token authentication.\n"
                              "command -v zeta-tool\n\n```sh\norchid publish --token SECRET\n```")
        deps = dependencies.analyze([row])[row["id"]]
        tools = {e["target"].lower(): e for e in deps["requires"] if e["kind"] == "tool"}
        self.assertIsNone(tools["orchid cli"]["available"])
        self.assertIsNone(tools["zeta-tool"]["available"])
        self.assertNotIn("SECRET", str(tools))

    def test_mutual_implementation_and_design_links_are_protected(self):
        app = item("platform", "Build Silk desktop apps.\n| Design guide, skill `rules-book` |")
        rules = item("rules-book", "Use the `platform` skill for the component API.\n"
                                 "Review the design rules before changing the screen.")
        deps = dependencies.analyze([app, rules])
        self.assertTrue(all(d["protected"] for d in deps.values()))
        self.assertTrue(all("双向" in str(d["warnings"]) for d in deps.values()))
        r = overlap.analyze([app, rules], deps)[0]
        self.assertEqual(r["kind"], "complement")
        self.assertTrue(r["review_together"])
        self.assertFalse(r["combination"])

    def test_examples_are_not_active_requirements(self):
        rows = [item("controller", """For example, invoke `/helper` skill.
示例：使用技能 helper。
Do not use the helper skill.
## Examples
Load the helper skill.
```bash
node scripts/demo.mjs
```
### More
[helper](../helper/SKILL.md)
## Operation
Run scripts/core.py and load the runner skill.""", assets=["SKILL.md", "scripts/core.py"]),
                item("helper", "Demo"), item("runner", "Do work")]
        d = dependencies.analyze(rows, instructions=["Example: use helper skill"])
        self.assertFalse(d["id-helper"]["protected"])
        self.assertTrue(d["id-runner"]["protected"])
        self.assertFalse(d["id-controller"]["warnings"])

    def test_unknown_target_and_external_file_are_different(self):
        rows = [item("unknown", "REQUIRED SKILL: `remote-assist`\n"
                                "See [schema](../templates/output.md)\n"
                                "See [rule](../missing/SKILL.md)")]
        deps = dependencies.analyze(rows)["id-unknown"]
        skills = {e["target"] for e in deps["requires"] if e["kind"] == "skill"}
        self.assertEqual(skills, {"remote-assist", "missing"})
        self.assertTrue(any("未" in e for e in deps["warnings"]))

    def test_known_skill_does_not_imply_every_referenced_asset_exists(self):
        caller = item("caller", "Load the owner skill.\nUse [form](../owner/form.md)")
        row = dependencies.analyze([caller, item("owner", "# Owner")])[caller["id"]]
        self.assertFalse(row["requires"][0]["available"])
        self.assertIn("form.md", str(row["warnings"]))

    def test_explicit_name_wins_over_casual_mention(self):
        rows = [item("run", "Use a modern editor and open a file.\nUse vue for forms."),
                item("editor", "Edit docs"), item("vue", "Web framework")]
        d = dependencies.analyze(rows, instructions=["You are an editor who works with Vue."])
        self.assertFalse(d["id-editor"]["protected"])
        self.assertFalse(d["id-vue"]["protected"])

    def test_slash_invocation_but_not_a_path_or_package_requirement(self):
        rows = [item("chart", "Launch the `/diagram` skill.\n"
                              "See /tmp/tools/helpers. Requires helpers 3 or above."),
                item("diagram", "Show a diagram"), item("helpers", "Provide help")]
        d = dependencies.analyze(rows)
        self.assertTrue(d["id-diagram"]["protected"])
        self.assertFalse(d["id-helpers"]["protected"])

    def test_chinese_guide_and_instructions(self):
        args = [item("quick-check", "参考说明，需要时读取。"), item("other", "必须加载技能 quick-check")]
        d = dependencies.analyze(args, instructions=["先用other解决问题"])
        self.assertTrue(d["id-other"]["protected"])
        self.assertEqual(["other"], d["id-quick-check"]["required_by"])

    def test_user_instruction_required_sibling_template_and_optional(self):
        rows = [
            item("coordinator", "Read [form](../builder/templates/report.md)\n"
                                "**REQUIRED SUB-SKILL:** toolkit:sign-off\n"
                                "If available, load the `example-helper` skill.\n"
                                "[status](references/status.md)"),
            item("builder", "Build", assets=["SKILL.md", "templates/report.md"]),
            item("sign-off", "Close"), item("example-helper", "Extra"),
            item("index", "Catalog"), item("status", "Check status"),
        ]
        d = dependencies.analyze(rows, instructions=["请先读取 ~/.tools/skills/index/SKILL.md"])
        for target in ("builder", "sign-off", "index"):
            self.assertTrue(d["id-"+target]["protected"])
        self.assertEqual(["coordinator"], d["id-builder"]["required_by"])
        self.assertFalse(d["id-status"]["protected"])
        self.assertFalse(d["id-example-helper"]["protected"])
        self.assertTrue(any(x["target"] == "example-helper" and x["optional"]
                            for x in d["id-coordinator"]["requires"]))
        self.assertTrue(any("references/status.md" in w for w in d["id-coordinator"]["warnings"]))
        json.dumps(d)

    def test_missing_external_script_and_forwarder_are_not_executed(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            (root / "dispatch.mjs").write_text('import "../../scripts/dispatch.mjs";')
            outside = root.parent / "unused-synthetic-path"
            (root / "unsafe.sh").symlink_to(outside)
            graph = dependencies.analyze([
                item("query", 'node "$PLUGIN_ROOT/scripts/lookup.mjs"\npython scripts/absent.py',
                     base=root, assets=["SKILL.md", "dispatch.mjs", "unsafe.sh"])
            ])["id-query"]
            deps = {entry["target"]: entry for entry in graph["requires"]}
            self.assertIsNone(deps["$PLUGIN_ROOT/scripts/lookup.mjs"]["available"])
            self.assertIsNone(deps["../../scripts/dispatch.mjs"]["available"])
            self.assertFalse(deps["scripts/absent.py"]["available"])
            self.assertTrue(graph["warnings"])

    def test_index_links_scripts_and_missing_guide(self):
        rows = [item("root", "[special](../leaf/SKILL.md)\n[missing](../gone/SKILL.md)\n"
                             "Use scripts/start\nRead `references/manual.md`",
                     assets=["SKILL.md", "scripts/start", "references/manual.md"]),
                item("leaf", "# Work\nPerform a migration.")]
        d = dependencies.analyze(rows)
        values = {e["target"]: e["available"] for e in d["id-root"]["requires"]}
        self.assertTrue(values["scripts/start"])
        self.assertTrue(values["references/manual.md"])
        self.assertFalse(values["gone"])
        self.assertEqual(d["id-leaf"]["required_by"], ["root"])
        self.assertTrue(d["id-leaf"]["capabilities"])
        self.assertEqual(analyze(*rows)[0]["kind"], "complement")

    def test_unreadable_not_a_source_of_recommendations(self):
        rows = [item("bad", "Read [x](../adjacent/SKILL.md)", readable=False),
                item("adjacent", "Read [x](../adjacent/SKILL.md)")]
        self.assertFalse(dependencies.analyze(rows)["id-adjacent"]["protected"])
        self.assertFalse(analyze(*rows))

    def test_sibling_directory_alias_and_linked_script_do_not_escape(self):
        with TemporaryDirectory() as td:
            p = Path(td)
            (p / "scripts").symlink_to(p.parent, target_is_directory=True)
            a = item("main", "Read [guide](../dir-alias/SKILL.md)", base=p,
                     assets=["scripts/some.js", "SKILL.md"])
            b = item("companion", "Process data.", directory="dir-alias")
            deps = dependencies.analyze([a, b])
            self.assertTrue(deps[b["id"]]["protected"])
            self.assertTrue(any("some.js" in x for x in deps[a["id"]]["warnings"]))


class CrossName(unittest.TestCase):
    def test_review_alternatives_without_losing_protected_paths(self):
        rows = [item("local", "Invoke the worker skill in a different context.",
                     "Execute an implementation plan with checkpoints."),
                item("worker", "Delegate to a new agent for each code change.",
                     "Plan execution by dispatching individual tasks.")]
        rec = analyze(*rows)[0]
        self.assertTrue(rec["review_together"])
        self.assertTrue(rec["review_reasons"])
        self.assertFalse(rec["combination"])

    def test_framework_test_integration_and_specialist_design(self):
        for left, right in [
            ("Orchid fast unit testing and mocking framework.",
             "Component testing for Petal interfaces. Covers Orchid and mock setup."),
            ("Tulip composition patterns for component libraries.",
             "Improve Tulip component render performance."),
            ("Deploy websites to Meadow using the Meadow CLI.",
             "Token-based authentication for Meadow CLI deployment."),
        ]:
            with self.subTest(left=left):
                rec = analyze(item("one", left), item("two", right))[0]
                self.assertTrue(rec["review_together"])
                self.assertTrue(rec["review_reasons"])
                self.assertFalse(rec["combination"])

    def test_different_tech_stacks_not_reviewed_for_same_verbs(self):
        a = item("apple", "Deploy resources on Saturn CLI.", repo="examples")
        b = item("berry", "Deploy resources on Mercury CLI.", repo="examples")
        self.assertFalse(any(r["review_together"] for r in analyze(a, b)))

    def test_incidental_dependencies_and_general_frameworks_do_not_trigger_review(self):
        docs = [
            item("helper", "Use the runner skill.", "Isolate changes before executing plans."),
            item("runner", "Use the helper skill.", "Execute plans with status reporting."),
            item("package", "Implement Astrid framework widgets and tests."),
            item("other", "Migrate Astrid code and run tests."),
        ]
        self.assertFalse(any(r["review_together"] for r in analyze(*docs)))

    def test_shared_script_and_query_function_can_share_an_entry_not_implementation(self):
        a = item("alpha", "node scripts/client.mjs lookup", "Query purchased invoices.")
        b = item("beta", "node scripts/client.mjs explain", "Explain an order.")
        c = item("delta", "node scripts/client.mjs backup", "Store a backup.")
        for row in (a, b, c):
            row.update(repo="toolkit", assets=["SKILL.md", "scripts/client.mjs"])
        records = analyze(a, b, c)
        self.assertEqual(len(records), 1)
        self.assertTrue(records[0]["combination"])
        self.assertIn("client.mjs", str(records[0]["evidence"]))

    def test_opposite_exclusive_preference_is_not_a_merge(self):
        a = item("prefer-a", "Always use fast mode over slow mode.")
        b = item("prefer-b", "Always use slow mode over fast mode.")
        self.assertEqual(analyze(a, b)[0]["kind"], "conflict")

    def test_coverage_direction_when_guides_share_a_topic_but_not_actions(self):
        a = item("basic", "Produce green apple juice with a cold press.")
        b = item("other", "Produce green apple juice with a cold press.\nCreate antioxidant labels.")
        self.assertEqual(analyze(b, a)[0]["covers"], b["id"])

    def test_common_layout_does_not_imply_shared_capabilities(self):
        layout = "\n## Features\n## Core\n## Development\n"
        a = item("loader", "Write database migrations."+layout, repo="bundle")
        b = item("solver", "Calculate fuel." +layout, repo="bundle")
        self.assertEqual(analyze(a, b), [])

    def test_two_scopes_retain_distinct_modes_when_an_entry_is_protected(self):
        a = item("ledger", "Review a diff for broken imports.", repo="one")
        b = item("whole", "Audit the whole repo for broken imports.", repo="one")
        d = dependencies.analyze([a, b], instructions=["Always run the ledger skill"])
        self.assertTrue(d[a["id"]]["protected"])
        r = overlap.analyze([a, b], d)[0]
        self.assertTrue(r["combination"])
        self.assertTrue(any("保留" in s for s in r["evidence"]))

    def test_exact_duplicate_requires_complete_package_agreement(self):
        text = "Run scripts/fetch.py after preparing a project."
        a = item("fetch", text, hash="one", assets=["SKILL.md", "scripts/fetch.py"])
        b = dict(a, id="id-fetch2", name="fetch2")
        self.assertEqual("duplicate", analyze(a, b)[0]["kind"])
        b.update(hash="two")
        result = analyze(a, b)[0]
        self.assertEqual("overlap", result["kind"])
        self.assertFalse(result["combination"])
        self.assertIn("配套", str(result["evidence"]))

    def test_directional_coverage_and_asset_veto(self):
        p = "## Printable exports\nExport invoices to PDF and embed signatures.\n"
        q = "## Accounting\nUpdate the ledger and reconcile all bank transfers."
        a, b = item("pdf", p), item("billing", p+q)
        result = analyze(a, b)[0]
        self.assertEqual(result["kind"], "covers")
        self.assertEqual(result["covers"], b["id"])
        self.assertIn("Accounting", result["unique"]["right"])
        self.assertGreater(result["coverage"]["left"], result["coverage"]["right"])
        a["assets"].append("scripts/stamp")
        self.assertNotEqual("covers", analyze(a, b)[0]["kind"])

    def test_rule_conflict_and_exception_to_unconditional_rule(self):
        for left, right in [
            ("Always use streaming output.", "Never use streaming output."),
            ("Always use streaming output.", "Always use streaming output unless the client forbids it."),
            ("必须使用流式输出。", "禁止使用流式输出。"),
        ]:
            with self.subTest(left=left, right=right):
                result = analyze(item("alpha", left), item("beta", right))[0]
                self.assertEqual(result["kind"], "conflict")
                self.assertFalse(result["combination"])
                self.assertTrue(result["review_together"])
                self.assertIn("第 1 行", str(result["evidence"]))
                self.assertIn(right[:10], str(result["evidence"]))
                self.assertTrue(result["evidence"])

    def test_same_domain_different_roles_distinguished_from_common_entry(self):
        repo = "example/team"
        a = item("build", "Implement a reliable queue backend in Quartz.", repo=repo)
        b = item("review", "Review a reliable queue backend in Quartz.", repo=repo)
        r = analyze(a, b)[0]
        self.assertEqual("complement", r["kind"])
        self.assertFalse(r["combination"])
        a = item("sweep", "Quality audit of the whole repository for redundant paths.", repo=repo)
        b = item("assess", "Quality review of a diff for redundant paths.", repo=repo)
        r = analyze(a, b)[0]
        self.assertTrue(r["combination"])
        self.assertEqual(r["kind"], "overlap")

    def test_does_not_recommend_by_name_or_repo_alone(self):
        shared = dict(repo="same-repo")
        a = item("topic-a", "# Quick Start\nBalance an aircraft for takeoff.", **shared)
        b = item("topic-b", "# Quick Start\nSimulate a protein-free crystal lattice.", **shared)
        self.assertEqual([], analyze(a, b))

    def test_no_cross_document_conflict_from_fenced_example(self):
        a = item("policy", "Always use streaming output.")
        b = item("reference", "Example:\n```\nNever use streaming output.\n```")
        self.assertFalse(any(x["kind"] == "conflict" for x in analyze(a, b)))

    def test_semantics_is_optional_and_only_for_recall(self):
        class Fake:
            def _encode(self, samples):
                return [[1., 0.] for _ in samples]
        class Broken:
            def _encode(self, samples):
                raise RuntimeError("model unavailable")
        rows = (item("a", "Trace server latency in production."),
                item("b", "Locate slow service requests."))
        self.assertEqual(analyze(*rows, semantic=Broken()), analyze(*rows))
        result = analyze(*rows, semantic=Fake())[0]
        self.assertEqual(result["kind"], "overlap")
        self.assertFalse(result["combination"])
        self.assertTrue(0 <= result["score"] <= 1)


class ResourceContext(unittest.TestCase):
    def test_nonruntime_contribution_files_are_only_optional(self):
        row = item("editing", "# Contributing\nPlease see [directions](CONTRIBUTING.md).\n"
                              "# Before generating\nRead [rules](references/policy.md).")
        deps = dependencies.analyze([row], instructions=["Use $editing"])["id-editing"]
        by_path = {x["target"]:x for x in deps["requires"]}
        self.assertTrue(by_path["CONTRIBUTING.md"]["optional"])
        self.assertFalse(by_path["references/policy.md"]["optional"])
        self.assertTrue(deps["instructed"])

    def test_common_ordered_phrases_in_procedures_can_recall_distinct_titles(self):
        phrase = "isolate signal record trace identify culprit replay case measure output explain root cause"
        one = item("source", "# Investigation\n"+phrase+"\n"+" ".join("alpha"+str(i) for i in range(145)),
                   desc="Inspect widgets abnormal runtime")
        two = item("repair", "# Reliability\n"+" ".join("gamma"+str(i) for i in range(140))+phrase+"\n"+phrase,
                   desc="Correct broken widgets")
        one_pair, = analyze(one,two)
        self.assertEqual(one_pair["kind"],"overlap")
        self.assertFalse(one_pair["combination"])
        self.assertIn("词对",str(one_pair["evidence"]))

    def test_same_boilerplate_or_schema_does_not_imply_same_workflow(self):
        block = "# Reading receipts\nThe timestamp field records year month day minute second and timezone. " * 8
        a = item("convert", block+"Generate invoices for printing.", "Produce invoices", repo="co/app")
        b = item("status", block+"Estimate expenses, then return totals.", "Summarize costs", repo="co/app")
        pair, = analyze(a,b)
        self.assertFalse(pair["combination"])
        self.assertFalse(pair["review_together"])
