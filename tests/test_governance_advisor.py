"""Recommendations use observed evidence, never a score or a source outage as a deletion vote."""
import unittest

from skill_engine.governance.advisor import recommend


def item(name="widget", state="unknown", **values):
    row = dict(id=name, name=name, source_type="git", hash="a"*64, readable=True, enabled=True,
               status="ok", codex="linked", warnings=[], tags=[], has_note=False, presets=[],
               upstream=dict(status=state, repo="demo/suite", path="skills/"+name,
                             confidence="confirmed", evidence=["observed"]),
               deployments=[], counts=dict(references=0, scripts=0), capabilities=["check widgets"],
               protected=False, requires=[], required_by=[], usage=None, assets=["SKILL.md"], preference="")
    return dict(row, **values)


def result(row, *others, relations=()):
    return recommend([row, *others], relations)[row["id"]]


class Advice(unittest.TestCase):
    def test_disappearance_or_outage_alone_does_not_imply_retirement(self):
        for state in ("missing", "unreachable", "unknown", "conflict"):
            advice = result(item(state=state, source_type="import"))
            self.assertEqual(advice["action"], "review")
            self.assertTrue(advice["reasons"])

    def test_separate_source_recovery_from_retention_and_protect_scripts(self):
        row = item(state="moved", source_type="import", protected=True, required_by=["downstream"])
        row["upstream"].update(missing_assets=["only-here.txt"], tree_equal=False)
        advice = result(row)
        self.assertEqual(advice["action"], "restore")
        self.assertEqual(advice["retention"], "keep")
        self.assertIn("only-here.txt", str(advice["risks"]))
        self.assertIn("downstream", str(advice))
        row = item(state="removed", counts=dict(references=0, scripts=1))
        self.assertEqual(result(row)["action"], "keep")
        retired = item(state="removed")
        retired["upstream"].update(prior_tree_equal=True, historical_guide=True, commit="e"*40)
        self.assertEqual(result(retired)["action"], "archive")

    def test_vendor_lookup_failure_is_a_review(self):
        row = item(state="removed")
        row["upstream"]["history"] = [{"status":"unreachable", "repo":"org/author"}]
        self.assertEqual(result(row)["action"], "review")

    def test_merger_requires_target_and_local_material_before_retirement(self):
        row = item("kit-legacy", "merged")
        row["upstream"].update(merged_into="skills/kit", reference="skills/kit/references/legacy.md")
        self.assertEqual(result(row)["action"], "review")
        main = item("kit", "matched")
        advice = result(row, main)
        self.assertEqual(advice["action"], "replace")
        self.assertFalse(advice["ready"])
        self.assertIn("references/legacy.md", str(advice))
        main["assets"].append("references/legacy.md")
        main["upstream"]["tree_equal"] = True
        self.assertFalse(result(row, main)["ready"])
        row["upstream"].update(revision="a",material_transfer={"reference_status":"identical"})
        main["upstream"]["revision"]="a"
        self.assertTrue(result(row, main)["ready"])
        row["protected"] = True
        self.assertEqual(result(row, main)["action"], "keep")

    def test_only_one_unreferenced_exact_copy_is_a_removal_candidate(self):
        rows = [item("one", "matched", codex="unlinked"), item("two", "matched", codex="unlinked")]
        rel = dict(left="one", right="two", kind="duplicate", combination=False, evidence=["fingerprint"])
        def counts():
            return [a["action"] for a in recommend(rows, [rel]).values()].count("remove")
        self.assertEqual(counts(), 1)
        rows[1]["protected"] = True
        self.assertEqual(result(rows[1], rows[0], relations=[rel])["action"], "keep")
        rows[0]["has_note"] = True
        self.assertEqual(counts(), 0)
        rows[0]["has_note"] = False
        rows[0]["deployments"] = [dict(agent="first", path="a", status="linked")]
        self.assertEqual(counts(), 0)
        rel.update(kind="overlap", score=1.0)
        self.assertEqual(counts(), 0)

    def test_critical_usage_and_preference_disable_retirement(self):
        self.assertEqual(result(item(state="removed", usage=dict(critical=1, selections=1)))["action"], "keep")
        self.assertEqual(result(item(state="removed", preference="keep"))["action"], "keep")
        self.assertTrue(result(item(state="removed", preference="ignore"))["ignored"])

    def test_no_unverified_restore_and_protect_external_owner(self):
        row = item(state="matched", source_type="import")
        row["upstream"].update(confidence="candidate", guide_equal=False)
        advice = result(row)
        self.assertTrue(advice["risks"])
        self.assertFalse(advice["ready"])
        row["deployments"] = [dict(agent="x", path="a", status="collision", application="Party")]
        self.assertEqual(result(row)["action"], "review")
        self.assertIn("Party", str(result(row)))

    def test_conflicts_and_ambiguous_links_never_suggest_combining(self):
        rows = [item("left", "matched"), item("right", "matched", hash="b"*64)]
        rel = dict(left="left", right="right", kind="conflict", combination=False, evidence=["different rules"])
        self.assertEqual(result(*rows, relations=[rel])["action"], "review")
        rel.update(kind="overlap", combination=True)
        self.assertEqual(result(*rows, relations=[rel])["action"], "combine")
        rows[0]["hash"] = ""
        self.assertEqual(result(*rows, relations=[rel])["action"], "review")

    def test_only_intragroup_dependencies_allow_conditional_group_replacement(self):
        topic = item("topic", "merged", required_by=["suite", "more"], protected=True)
        other = item("more", "merged", required_by=["topic"], protected=True)
        parent = item("suite", "matched")
        for r in [topic, other]:
            r["upstream"].update(merged_into="skills/suite", commit="a", revision="b",
                                 reference="skills/suite/references/"+r["name"]+".md")
        parent["upstream"]["revision"] = "b"
        actual = result(topic, other, parent)
        self.assertEqual(actual["action"], "replace")
        self.assertFalse(actual["ready"])
        self.assertTrue(actual["group_only"])
        topic["required_by"].append("external")
        self.assertEqual(result(topic, other, parent)["action"], "keep")
        topic["required_by"].pop()
        topic["instructed"] = True
        self.assertEqual(result(topic, other, parent)["action"], "keep")
        topic["instructed"] = False
        other["upstream"]["commit"] = "different"
        self.assertEqual(result(topic, other, parent)["action"], "keep")

    def test_local_edits_of_retired_guide_must_be_reviewed(self):
        row = item(state="removed")
        row["upstream"]["historical_guide"] = False
        self.assertEqual(result(row)["action"], "review")

    def test_visible_unregistered_copy_and_unknown_snapshot_never_marked_for_removal(self):
        rel = dict(left="one", right="two", kind="duplicate", combination=False, evidence=["fingerprint"])
        for codex in ("unknown","linked","disabled"):
            rows = [item("one", "matched", codex=codex), item("two", "matched", codex=codex)]
            self.assertNotIn("remove", [v["action"] for v in recommend(rows,[rel]).values()])

    def test_group_replacements_never_ready_with_missing_agent_or_different_revisions(self):
        row = item("old", "merged", deployments=[dict(agent="agent-a",status="linked",path="a")])
        row["upstream"].update(merged_into="skills/new", reference="skills/new/references/old.md", revision="a")
        main = item("new", "matched", assets=["SKILL.md","references/old.md"])
        main["upstream"].update(tree_equal=True, revision="b")
        self.assertFalse(result(row, main)["ready"])
        main["upstream"]["revision"]="a"
        self.assertFalse(result(row, main)["ready"])
        self.assertIn("agent-a",str(result(row,main)["risks"]))

    def test_read_only_reference_without_a_tool_is_optional_not_auto_removed(self):
        row = item(state="matched", description="Static quick reference for shortcut levels. Display only.")
        self.assertTrue(result(row)["optional_entry"])
        self.assertNotEqual(result(row)["action"], "remove")
        row["counts"]["scripts"] = 1
        self.assertFalse(result(row)["optional_entry"])
        row["counts"]["scripts"] = 0
        row["protected"] = True
        self.assertFalse(result(row)["optional_entry"])
        row.update(protected=False, description="Generates fresh benchmarks and runs the full build")
        self.assertFalse(result(row)["optional_entry"])

    def test_locally_customized_attachment_is_not_a_disposable_template(self):
        row = item(state="removed")
        row["upstream"].update(prior_tree_equal=False, prior_differences=["notes/custom.md"])
        self.assertEqual(result(row)["action"],"review")
        self.assertIn("notes/custom.md",str(result(row)))


class Assessment(unittest.TestCase):
    def retired(self, **changes):
        row = item("calendar", "removed", guide="# Release planning\n## Capacity budget\n- Reserve 4 hours per shift.")
        row["upstream"].update(prior_tree_equal=True, historical_guide=True, commit="f"*40)
        return dict(row, **changes)

    def merger(self, **changes):
        r = item("kit-old", "merged", guide="# Window size\n- Use 24 hours.")
        r["upstream"].update(merged_into="skills/kit", revision="a", commit="b", historical_guide=True,
                             reference="skills/kit/references/old.md",
                             material_transfer=dict(reference_status="changed", total=0,
                                                    identical=[], changed=[], missing=[], unknown=[]))
        main = item("kit", "matched", hash="b"*64, assets=["SKILL.md","references/old.md"])
        main["upstream"].update(tree_equal=True, revision="a")
        return dict(r, **changes), main

    def answer(self, advice):
        part = advice["assessment"]
        self.assertTrue(part["why"].strip())
        self.assertTrue(part["successor"]["answer"].strip())
        self.assertTrue(part["losses"])
        for loss in part["losses"]:
            self.assertGreaterEqual(loss["line"], 0)
            self.assertTrue(loss["text"].strip())
        return part

    def test_no_successor_is_a_conclusion_with_local_evidence(self):
        advice = result(self.retired())
        a = self.answer(advice)
        self.assertEqual((advice["retention"], a["intent"]), ("archive","archive"))
        self.assertEqual(a["successor"]["status"], "none")
        self.assertEqual(a["successor"]["targets"], [])
        self.assertIn("上游", a["why"])
        self.assertIn("4 hours", str(a["losses"]))
        self.assertTrue(any(x["line"]>0 and x["path"]=="SKILL.md" for x in a["losses"]))
        self.assertFalse(advice["ready"])

    def test_unlinked_extra_files_block_archive_including_binaries(self):
        for filename in ("AGENTS.md","references/tone.md","forms/v1.dat"):
            row = self.retired(assets=["SKILL.md",filename])
            advice = result(row)
            a = self.answer(advice)
            self.assertTrue(a["asset_review"])
            self.assertEqual((a["intent"],advice["action"],advice["retention"]), ("archive","review","review"))
            self.assertIn(filename, str(a["losses"]))
            self.assertEqual(a["losses"][0]["path"],filename)
            self.assertNotIn("未发现强依赖、脚本或独立规则集", str(advice))
            self.assertFalse(advice["ready"])

    def test_merger_names_one_target_and_warns_about_changed_and_missing_files(self):
        row, target = self.merger(assets=["SKILL.md","examples/other.md","references/v1.md"])
        row["upstream"]["material_transfer"].update(total=2,changed=["examples/other.md"],missing=["references/v1.md"])
        advice = result(row,target)
        a = self.answer(advice)
        self.assertEqual(a["successor"]["status"],"conditional")
        self.assertEqual(a["successor"]["targets"],[dict(id="kit",name="kit",reference="references/old.md")])
        self.assertIn("references/old.md",a["successor"]["answer"])
        self.assertIn("v1.md",str([x for x in a["losses"] if x["kind"]=="transfer"]))
        self.assertIn("other.md",str([x for x in a["losses"] if x["kind"]=="transfer"]))
        self.assertTrue(a["asset_review"])
        self.assertFalse(advice["ready"])

    def test_empty_replacement_is_not_a_successor(self):
        row, target = self.merger()
        row["upstream"]["material_transfer"]["reference_status"]="empty"
        advice = result(row,target)
        self.assertEqual(advice["action"],"review")
        self.assertEqual(self.answer(advice)["successor"]["status"],"none")
        self.assertFalse(advice["ready"])

    def test_protection_cascades_to_other_group_members(self):
        row, main = self.merger(protected=True,required_by=["other"])
        other, _ = self.merger(id="other",name="other",protected=True,required_by=["outside"])
        advice = result(row,other,main)
        self.assertNotEqual(advice["action"],"replace")
        self.assertFalse(advice["group_only"])
        self.assertIn("other", str(advice["assessment"]))

    def test_semantic_neighbour_and_retiring_peer_are_not_replacements(self):
        row = self.retired()
        candidate = item("mirror", "matched", hash="b"*64)
        p = dict(left="calendar",right="mirror",kind="overlap",combination=False,evidence=["近似"],score=.99)
        def answer():
            return self.answer(result(row,candidate,relations=[p]))["successor"]
        self.assertEqual(answer()["targets"],[])
        p.update(kind="covers", covers="calendar")
        self.assertEqual(answer()["targets"],[])
        p["covers"]="mirror"
        self.assertEqual(answer()["status"],"partial")
        self.assertEqual(answer()["targets"][0]["name"],"mirror")
        candidate["upstream"].update(status="removed", prior_tree_equal=True,commit="d"*40)
        self.assertFalse(answer()["targets"])

    def test_duplicate_survivor_is_retained_even_if_both_sources_retired(self):
        a = self.retired(codex="unlinked")
        b = self.retired(id="backup",name="backup",codex="unlinked")
        pair = dict(left="calendar",right="backup",kind="duplicate",combination=False,evidence=["same"])
        outcomes = recommend([a,b],[pair])
        rep, = [uid for uid,v in outcomes.items() if v["retention"]=="keep"]
        other, = [v for uid,v in outcomes.items() if uid!=rep]
        target = self.answer(other)["successor"]
        self.assertEqual(target["status"],"duplicate")
        self.assertEqual(target["targets"][0]["id"],rep)
        self.assertIn("入口",str(other["assessment"]["losses"]))

    def test_combination_is_joint_not_replacement_and_restoration_not_a_successor(self):
        a = item("global", "matched", source_type="import")
        b = item("patch", "matched", hash="b"*64)
        p = dict(left="global",right="patch",kind="overlap",combination=True,
                 evidence=["same process"],review_reasons=["范围不同"])
        adv = result(a,b,relations=[p])
        self.assertEqual(adv["action"],"restore")
        x = self.answer(adv)
        self.assertEqual(x["intent"],"combine")
        self.assertEqual(x["successor"]["status"],"joint")
        self.assertIn("patch",x["successor"]["answer"])
        self.assertIn("范围不同",str(x))

    def test_optional_entry_must_preserve_the_call_and_keep_preferences_win(self):
        row = item("shortcuts", "matched", description="Static quick reference only.")
        a = self.answer(result(row))
        self.assertEqual(a["intent"],"optional")
        self.assertEqual(a["successor"]["status"],"none")
        self.assertIn("shortcuts",str(a["losses"]))
        row["preference"]="keep"
        self.assertEqual(self.answer(result(row))["intent"],"keep")

    def test_incomplete_assets_and_unverified_sources_never_receive_a_substitute(self):
        for row in (self.retired(hash="",readable=False), item(state="conflict"),item(state="unreachable")):
            part = self.answer(result(row))
            self.assertEqual(part["intent"],"review")
            self.assertEqual(part["successor"]["targets"],[])

    def test_joint_entries_do_not_list_shared_rules_as_lost(self):
        shared = "# Rules\n- Always do a dry run.\n- Never omit the report.\n- Stop in 10 seconds.\n"
        left = item("author",guide=shared+"- Check spelling and audience.")
        right = item("editor",guide=shared+"- Compare the final layout.",hash="b"*64)
        pair = dict(left="author",right="editor",kind="overlap",combination=True,evidence=[])
        a = self.answer(result(left,right,relations=[pair]))
        self.assertNotIn("dry run", str(a["losses"]))
        self.assertNotIn("10 seconds", str(a["losses"]))
        self.assertIn("spelling", str(a["losses"]))

    def test_spelling_variant_or_similarity_alone_does_not_establish_substitution(self):
        left = self.retired(capabilities=["规划"])
        right = item("release", "matched", hash="b"*64,capabilities=["规划"])
        p = dict(left="calendar",right="release",kind="overlap",combination=False,evidence=[])
        def status():
            return self.answer(result(left,right,relations=[p]))["successor"]["status"]
        self.assertEqual(status(),"none")
        p["shared_procedure"] = True
        self.assertEqual(status(),"partial")
        right["capabilities"]=["测试"]
        self.assertEqual(status(),"none")

    def test_review_block_on_policy_conflict_and_unverifiable_prior_content(self):
        row = self.retired()
        peer = item("other",hash="b"*64)
        rel = dict(left="calendar",right="other",kind="conflict",combination=False,evidence=["different rules"])
        self.assertEqual(result(row,peer,relations=[rel])["action"],"review")
        del row["upstream"]["prior_tree_equal"]
        self.assertEqual(result(row)["action"],"review")

    def test_identical_content_is_not_listed_as_lost_and_the_trigger_still_matters(self):
        row, target = self.merger(assets=["SKILL.md","file.md"])
        row["upstream"]["material_transfer"].update(total=1,identical=["file.md"],reference_status="identical")
        res = result(row,target)
        self.assertTrue(res["ready"])
        evidence = self.answer(res)
        self.assertFalse(evidence["asset_review"])
        self.assertFalse(any(x["kind"] in {"guide","attachment","transfer"} for x in evidence["losses"]))
        self.assertIn("旧名称",str(evidence["losses"]))

    def test_recovery_is_not_the_reason_to_keep_or_review(self):
        row = item("app","matched",source_type="import",
                   requires=[dict(optional=False,target="Runner CLI",available=False)])
        advice = result(row)
        self.assertEqual(advice["action"],"restore")
        self.assertIn("Runner CLI", self.answer(advice)["why"])
        row["requires"]=[]
        peer = item("other",hash="b"*64)
        rel = dict(left="app",right="other",kind="conflict",combination=False,evidence=["disagree on defaults"])
        a = self.answer(result(row,peer,relations=[rel]))
        self.assertIn("other",a["why"])
        self.assertIn("disagree on defaults",str(a["losses"]))

    def test_unusable_main_or_excluded_upgrade_cannot_anchor_migration(self):
        old, main = self.merger()
        old["upstream"]["material_transfer"]["reference_status"]="identical"
        main["requires"]=[dict(optional=False,target="Tool service",available=False)]
        for protected in (True,False):
            main["protected"]=protected
            advice=result(old,main)
            self.assertFalse(advice["ready"])
            self.assertIn("Tool service",str(self.answer(advice)))
        main["requires"]=[]
        main["upstream"]["tree_equal"]=False
        old.update(protected=True,required_by=["kit"])
        for pref in ("keep","ignore"):
            main["preference"]=pref
            advice=result(old,main)
            self.assertEqual(advice["retention"],"keep")
            self.assertFalse(advice["group_only"])

    def test_combo_needs_a_retained_and_functioning_partner(self):
        row = item("one","matched",source_type="import")
        peer = item("two","matched",hash="b"*64,status="broken")
        pair = dict(left="one",right="two",kind="overlap",combination=True,evidence=["shared wording"])
        adv=result(row,peer,relations=[pair])
        self.assertEqual(adv["action"],"restore")
        self.assertEqual(adv["retention"],"review")
        self.assertEqual(self.answer(adv)["successor"]["targets"],[])

    def test_static_duplicate_never_loses_its_only_representative(self):
        a,b = [item(n,"matched",codex="unlinked",description="Display only") for n in ("one","two")]
        pair = dict(left="one",right="two",kind="duplicate",combination=False,evidence=[])
        decisions=recommend([a,b],[pair])
        removed, = [r for r in decisions.values() if r["retention"]=="remove"]
        self.assertEqual(self.answer(removed)["successor"]["status"],"duplicate")
        b.update(requires=[dict(optional=False,target="SDK",available=False)])
        self.assertFalse(any(p["retention"]=="remove" for p in recommend([a,b],[pair]).values()))
