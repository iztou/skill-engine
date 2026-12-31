"""Upstream evidence comes from committed trees, never the working directory or application reports."""
from pathlib import Path
import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from skill_engine.governance.upstream import verify


def guide(name, body="An example"):
    return f"---\nname: {name}\n---\n{body}\n"


def skill(name="example", path="skills/example", repo="sample/repo", **fields):
    return dict(id="id-" + name, name=name, guide=guide(name), assets=["SKILL.md"],
                candidates=[dict(repo=repo, path=path, kind="lock", **fields)])


class Upstream(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "source"
        self.repo.mkdir()
        self.clones = {"sample/repo": self.repo}
        self.git("init", "-q", "-b", "main")
        self.write("skills/example/SKILL.md", guide("example"))
        self.start = self.commit()

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
             "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", *args],
            cwd=self.repo, text=True).strip()

    def write(self, name, content):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "revise collection")
        return self.git("rev-parse", "HEAD")

    def check(self, row=None, **kwargs):
        row = row or skill()
        return verify([row], self.clones, **kwargs)[row["id"]]

    def test_live_commit_branch_not_pinned_or_dirty_tree(self):
        self.git("branch", "previous")
        self.write("skills/example/SKILL.md", guide("example", "v2"))
        current = self.commit()
        self.write("skills/example/SKILL.md", guide("unrelated"))
        row = skill(revision=self.start)
        row["assets"].append("references/rule.md")
        messages = []
        result = self.check(row, progress=messages.append)
        self.assertTrue(messages)
        self.assertEqual((result["status"], result["revision"]), ("matched", current))
        self.assertFalse(result["guide_equal"])
        self.assertEqual(result["missing_assets"], ["references/rule.md"])
        self.assertTrue(self.check(skill(branch="previous"))["guide_equal"])
        self.assertIn("unrelated", (self.repo / "skills/example/SKILL.md").read_text())

    def test_only_identified_guides_may_bind(self):
        self.write("SKILL.md", guide("root"))
        self.write("skills/alias/SKILL.md", guide("alias-example"))
        self.write("skills/bad/SKILL.md", guide("another"))
        (self.repo / "skills/linked").mkdir()
        (self.repo / "skills/linked/SKILL.md").symlink_to("../../SKILL.md")
        self.commit()
        self.assertEqual(self.check(skill("root", ""))["status"], "matched")
        self.assertEqual(self.check(skill("alias-example", "skills/alias"))["status"], "matched")
        row = skill("alias", "skills/alias")
        row["guide"] = guide("alias-example")
        self.assertEqual(self.check(row)["status"], "matched")
        self.assertEqual(self.check(skill("bad", "skills/bad"))["status"], "conflict")
        self.assertNotEqual(self.check(skill("linked", "skills/linked"))["status"], "matched")

    def test_repository_removal_vs_unproven_absence(self):
        (self.repo / "skills/example/SKILL.md").unlink()
        self.write("README.md", "documentation")
        deletion = self.commit()
        result = self.check()
        self.assertEqual(result["status"], "removed")
        self.assertEqual(result["commit"], deletion)
        self.assertEqual(self.check(skill("absent", "absent"))["status"], "missing")

    def test_packed_topic_requires_history_and_live_guide(self):
        self.write("skills/kit/SKILL.md", guide("kit"))
        self.write("skills/kit-shapes/SKILL.md", guide("kit-shapes"))
        self.write("skills/kit-other/SKILL.md", guide("kit-other"))
        self.write("skills/kit/references/other.md", "preexisting note")
        self.commit()
        for suffix in ("shapes", "other"):
            (self.repo / f"skills/kit-{suffix}/SKILL.md").unlink()
        self.write("skills/kit/references/shapes.md", "Shape reference")
        self.write("skills/kit/SKILL.md", guide("kit", "[shapes](references/shapes.md)"))
        removal = self.commit()
        result = self.check(skill("kit-shapes", "skills/kit-shapes"))
        self.assertEqual(result["status"], "merged")
        self.assertEqual(result["commit"], removal)
        self.assertEqual(result["reference"], "skills/kit/references/shapes.md")
        self.assertEqual(result["merged_into"], "skills/kit")
        self.assertEqual(self.check(skill("kit-other", "skills/kit-other"))["status"], "removed")
        self.assertEqual(self.check(skill("kit-other", "old/unproven"))["status"], "missing")

    def test_changed_location_and_ambiguous_alternatives(self):
        (self.repo / "skills/example").rename(self.repo / "example")
        self.commit()
        result = self.check()
        self.assertEqual((result["status"], result["path"]), ("moved", "example"))
        self.assertEqual(result["history"][0]["path"], "skills/example")
        self.write("additional/example/SKILL.md", guide("example"))
        self.commit()
        self.assertEqual(self.check()["status"], "conflict")

    def test_historical_vendor_is_checked_against_actual_source(self):
        self.write("meta.ts", """export const vendors = {
          'suite': { source: 'https://github.com/real/suite', skills: { example: 'example' } }
        }""")
        self.commit()
        (self.repo / "meta.ts").unlink()
        (self.repo / "skills/example/SKILL.md").unlink()
        self.write("README.md", "end mirror")
        removal = self.commit()
        row = skill()
        row["sync"] = "# Sync Info\n- **Source:** `vendor/suite/skills/example`\n"
        self.assertNotIn(self.check(row)["status"], {"matched", "moved"})
        self.repo = self.root / "vendor"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.write("skills/example/SKILL.md", guide("example"))
        expected = self.commit()
        self.clones["real/suite"] = self.repo
        result = self.check(row)
        self.assertEqual((result["status"], result["repo"], result["revision"]), ("moved", "real/suite", expected))
        self.assertEqual(result["history"][0]["commit"], removal)

    def test_invalid_input_and_offline_never_start_git(self):
        rows = [skill(repo="https://key:secret@github.com/example/repo"),
                skill(path="../secrets"), skill(branch="--upload-pack=whoami"), skill(repo="acme/absent")]
        with patch("subprocess.Popen", side_effect=AssertionError("unexpected subprocess")):
            for row in rows:
                result = self.check(row)
                self.assertEqual(result["status"], "unknown")
                self.assertNotIn("secret", json.dumps(result))

    def test_offline_configuration_and_multisource_conflicts(self):
        marker = self.root / "hook"
        self.git("config", "core.fsmonitor", f"touch {marker}")
        self.git("config", "diff.external", f"touch {marker}")
        row = skill()
        row["candidates"].append(dict(repo="different/repo", path="skills/example"))
        self.clones["different/repo"] = self.repo
        with patch.dict(os.environ, {"GIT_DIR": str(self.root / "invalid")}):
            self.assertEqual(self.check(row)["status"], "conflict")
        self.assertFalse(marker.exists())

    def test_git_blob_evidence_catches_changed_asset_even_when_guide_matches(self):
        self.write("skills/example/reference.md", "before")
        self.write("skills/example/new.sh", "hello")
        rev = self.commit()
        row = skill()
        row["blobs"] = {name: self.git("rev-parse", f"{rev}:skills/example/{name}")
                        for name in ("SKILL.md", "reference.md", "new.sh")}
        row["assets"] = list(row["blobs"])
        self.assertTrue(self.check(row)["tree_equal"])
        self.write("skills/example/reference.md", "different")
        (self.repo / "skills/example/new.sh").unlink()
        self.write("skills/example/extra.md", "untracked locally")
        self.commit()
        result = self.check(row)
        self.assertTrue(result["guide_equal"])
        self.assertFalse(result["tree_equal"])
        self.assertEqual(result["added_assets"], ["extra.md"])
        self.assertEqual(result["missing_assets"], ["new.sh"])
        self.assertEqual(result["changed_assets"], ["reference.md"])

    def test_search_pinned_tree_for_weak_hint(self):
        row = skill(path="guess/example")
        row["candidates"][0]["kind"] = "family"
        result = self.check(row)
        self.assertEqual((result["status"], result["path"]), ("matched", "skills/example"))
        self.assertTrue(result["discovered"])
        self.write("other/example/SKILL.md", guide("example"))
        self.commit()
        self.assertEqual(self.check(row)["status"], "conflict")

    def test_no_candidate_reverse_lookup_is_opt_in_by_import_and_no_new_requests(self):
        self.write("skills/cousin/SKILL.md", guide("cousin"))
        self.commit()
        orphan = dict(skill("cousin"), source_type="import", candidates=[])
        self.assertEqual(self.check(orphan)["status"], "unknown")
        with patch("skill_engine.governance.git_history._clone", side_effect=AssertionError) as mock:
            results = verify([orphan, skill()], self.clones, online=True)
            self.assertTrue(results[orphan["id"]]["discovered"])
            self.assertEqual(results[orphan["id"]]["repo"], "sample/repo")
            mock.assert_not_called()
        for key, value in (("source_type", "local"), ("guide", ""), ("readable", False)):
            item = dict(orphan, **{key:value})
            self.assertEqual(verify([skill(), item], self.clones)[item["id"]]["status"], "unknown")

    def test_weak_direct_child_and_conflicting_guesses(self):
        self.write("other/SKILL.md", guide("other"))
        self.commit()
        row = skill("other", "guessed/other")
        row["candidates"][0]["kind"] = "mention"
        found = self.check(row)
        self.assertEqual(found["path"], "other")
        self.assertTrue(found["discovered"])

    def test_public_lookup_scrubs_credentials_and_forbids_hook_or_external_redirect(self):
        with patch("subprocess.run") as runner:
            runner.side_effect = subprocess.TimeoutExpired(["secret"], 0)
            result = verify([skill()], {}, online=True)["id-example"]
        self.assertEqual(result["status"], "unreachable")
        self.assertNotIn("secret", json.dumps(result))
        command, opts = runner.call_args
        self.assertIn("https://github.com/sample/repo.git", command[0])
        self.assertIn("http.followRedirects=false", command[0])
        self.assertIn("core.hooksPath=" + os.devnull, command[0])
        self.assertEqual(opts["env"]["GIT_CONFIG_GLOBAL"], os.devnull)
        self.assertEqual(opts["env"]["GIT_ALLOW_PROTOCOL"], "https")
        self.assertNotIn("HOME", opts["env"])

    def test_missing_offline_repository_evidence_never_uses_candidate_as_path(self):
        row = skill(path="--upload-pack=foo")
        with patch("subprocess.Popen", side_effect=AssertionError):
            self.assertEqual(self.check(row)["status"], "unknown")
            self.assertEqual(self.check(skill(repo=None))["status"], "unknown")
            self.assertEqual(self.check(skill(path=["oops"]))["status"], "unknown")

    def test_equal_tree_needs_modes_and_complete_hash_not_deployment_health(self):
        row = skill()
        row["blobs"] = {"SKILL.md": self.git("rev-parse", "HEAD:skills/example/SKILL.md")}
        row["warnings"] = ["部署路径已被其他技能接管。"]
        row["hash"] = "stable"
        row["executables"] = []
        self.assertTrue(self.check(row)["tree_equal"])
        row["executables"] = ["SKILL.md"]
        result = self.check(row)
        self.assertFalse(result["tree_equal"])
        self.assertEqual(result["mode_changes"], ["SKILL.md"])
        row["executables"] = []
        row["hash"] = ""
        self.assertFalse(self.check(row)["tree_equal"])

    def test_old_name_must_match_before_inferring_removal(self):
        (self.repo / "skills/example/SKILL.md").unlink()
        self.write("README", "removed")
        self.commit()
        row = skill("other", "skills/example")
        self.assertEqual(self.check(row)["status"], "conflict")
        row["guide"] = "untrusted document without declaration"
        self.assertEqual(self.check(row)["status"], "unknown")

    def test_deleted_skill_may_move_to_root_or_merge_into_root_router(self):
        (self.repo / "skills/example/SKILL.md").unlink()
        self.write("SKILL.md", guide("example", "new location"))
        self.commit()
        row = self.check()
        self.assertEqual((row["status"], row["path"]), ("moved", ""))
        self.write("skills/product-upload/SKILL.md", guide("product-upload"))
        self.commit()
        (self.repo / "skills/product-upload/SKILL.md").unlink()
        self.write("SKILL.md", guide("product", "[see topic](references/upload.md)"))
        self.write("references/upload.md", "# Upload")
        self.commit()
        row = self.check(skill("product-upload", "skills/product-upload"))
        self.assertEqual((row["status"], row["merged_into"]), ("merged", ""))

    def test_retirement_evidence_is_a_fixed_label_not_commit_text(self):
        (self.repo / "skills/example/SKILL.md").unlink()
        self.write("README", "more")
        self.git("add", "-A")
        self.git("commit", "-qm", "chore: retire deprecated example skill SECRET-do-not-echo")
        result = self.check()
        self.assertEqual(result["removal_reason"], "deprecated")
        self.assertNotIn("SECRET", json.dumps(result))

    def test_distinguish_network_error_timeout_and_missing_local_objects(self):
        row = skill()
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(["secret"], 1)):
            timeout = verify([row], {}, online=True)["id-example"]
        with patch("subprocess.run", side_effect=subprocess.CalledProcessError(1, "hidden")):
            network = verify([row], {}, online=True)["id-example"]
        local = verify([row], {"sample/repo": self.root / "absent"})["id-example"]
        self.assertEqual(timeout["error_kind"], "timeout")
        self.assertEqual(network["error_kind"], "network")
        self.assertEqual(local["error_kind"], "local")
        self.assertNotIn("hidden", str(network))

    def test_same_slug_disambiguate_only_by_unique_past_blob(self):
        row = skill()
        row.update(blobs={"SKILL.md":self.git("rev-parse", self.start+":skills/example/SKILL.md")})
        row["candidates"][0]["kind"] = "mention"
        self.write("skills/example/SKILL.md", guide("example", "newer"))
        self.write(".host/skills/example/SKILL.md", guide("example", "custom variant"))
        self.commit()
        result = self.check(row)
        self.assertEqual(result["status"], "matched")
        self.assertEqual(result["path"], "skills/example")
        self.assertTrue(result["historical_guide"])
        self.assertTrue(result["discovered"])
        self.assertEqual(result["history"][0]["path"], ".host/skills/example")
        self.write(".host/skills/example/SKILL.md", row["guide"])
        self.commit()
        self.assertEqual(self.check(row)["status"], "conflict")

    def test_removed_local_edits_distinct_from_original(self):
        row = skill()
        row["guide"] += "locally changed"
        self.git("rm", "-q", "skills/example/SKILL.md")
        self.commit()
        result = self.check(row)
        self.assertEqual(result["status"], "removed")
        self.assertFalse(result["historical_guide"])
        self.assertTrue(self.check()["historical_guide"])

    def test_transient_public_clone_is_retried_only_once_then_reused(self):
        from skill_engine.governance.git_history import GitError
        with patch("skill_engine.governance.git_history._clone",
                   side_effect=[GitError("offline", "network"), self.repo]) as clone:
            rows = [skill(), skill("other","other")]
            result = verify(rows, {}, online=True)
            self.assertEqual(result["id-example"]["status"], "matched")
            self.assertEqual(clone.call_count, 2)

    def test_earlier_local_release_distinct_from_description_only_edit(self):
        row = skill()
        row["blobs"] = {"SKILL.md":self.git("rev-parse", self.start+":skills/example/SKILL.md")}
        self.write("skills/example/SKILL.md", guide("example","notice changed"))
        self.commit()
        self.git("rm", "-q", "skills/example/SKILL.md")
        self.commit()
        result = self.check(row)
        self.assertFalse(result["prior_equal"])
        self.assertTrue(result["historical_guide"])
        self.assertFalse(result["description_only"])
        row = skill()
        row["guide"] = guide("example","notice changed").replace("name: example","name: example\ndescription: revised")
        result = self.check(row)
        self.assertTrue(result["description_only"])
        self.assertFalse(result["historical_guide"])
        row["guide"] = row["guide"].replace("description: revised", "allowed-tools: extra")
        self.assertFalse(self.check(row)["description_only"])

    def test_new_host_script_warned_separately_from_local_dependencies(self):
        self.write("skills/example/SKILL.md", guide("example", "Run node $PLUGIN_ROOT/scripts/render.mjs"))
        self.commit()
        r = self.check()
        self.assertIn("$PLUGIN_ROOT/scripts/render.mjs", r["host_requirements"])
        self.assertNotIn("Run node", json.dumps(r))

    def test_preexisting_same_name_and_different_blob_is_not_a_move(self):
        self.write("vendor/example/SKILL.md", guide("example","unrelated"))
        self.commit()
        self.git("rm", "-q", "skills/example/SKILL.md")
        self.commit()
        self.assertNotEqual(self.check()["status"], "moved")

    def test_compare_complete_previous_tree_with_local_changes_and_extra_resources(self):
        row = skill()
        self.write("skills/example/rules/source.md", "upstream")
        self.commit()
        row.update(hash="abc", executables=[], assets=["SKILL.md","rules/source.md","custom.md"],
                   blobs={"SKILL.md":self.git("rev-parse", "HEAD:skills/example/SKILL.md"),
                          "rules/source.md":"0"*40, "custom.md":"a"*40})
        self.git("rm", "-qr", "skills/example")
        self.commit()
        result = self.check(row)
        self.assertTrue(result["prior_equal"])
        self.assertFalse(result["prior_tree_equal"])
        self.assertEqual(result["prior_differences"],["custom.md","rules/source.md"])

    def _consolidate(self, reference):
        row = skill()
        row["blobs"] = {"SKILL.md": self.git("rev-parse", "HEAD:skills/example/SKILL.md")}
        self.git("rm", "-qr", "skills/example")
        self.write("skills/guide/SKILL.md", guide("guide", "[example](references/example.md)"))
        self.write("skills/guide/references/example.md", reference)
        return row

    def test_material_transfer_uses_package_blobs_without_reading_attachment_text(self):
        self.write("skills/example/refs/document.md", "brief")
        self.write("skills/example/rules/moved.md", "renamed")
        self.write("skills/example/refs/absent.md", "gone")
        self.write("skills/example/scripts/run.sh", "exec mode changed")
        self.write("skills/example/refs/link.md", "a file")
        self.commit()
        files = ["refs/document.md", "rules/moved.md", "refs/absent.md", "scripts/run.sh", "refs/link.md"]
        digests = {p: self.git("rev-parse", "HEAD:skills/example/" + p) for p in files}
        row = self._consolidate("rewritten chapter")
        row["assets"].extend(files + ["no-digest.md"])
        row["blobs"].update(digests)
        row["executables"] = ["scripts/run.sh"]
        self.write("skills/guide/references/data/document.md", "revised")
        self.write("skills/guide/references/new-name.md", "renamed")
        self.write("skills/guide/scripts/run.sh", "exec mode changed")
        self.write("skills/guide-nested/refs/absent.md", "gone")
        self.write("skills/guide/nested/SKILL.md", guide("nested"))
        self.write("skills/guide/nested/refs/absent.md", "gone")
        (self.repo / "skills/guide/references/link.md").symlink_to("new-name.md")
        self.commit()
        from skill_engine.governance.git_history import Tree
        original = Tree.text
        read = set()

        def track(tree, oid):
            read.add(oid)
            return original(tree, oid)

        with patch.object(Tree, "text", track):
            result = self.check(row)
        self.assertEqual(result["status"], "merged")
        self.assertEqual(result["material_transfer"], dict(
            reference_status="changed", identical=["rules/moved.md"], changed=["refs/document.md"],
            missing=["refs/absent.md"], unknown=["no-digest.md", "refs/link.md", "scripts/run.sh"], total=6))
        self.assertNotIn(self.git("rev-parse", "HEAD:skills/guide/references/example.md"), read)
        self.assertNotIn(digests["rules/moved.md"], read)

    def test_merged_principal_status_and_list_bounds(self):
        row = self._consolidate(guide("example"))
        self.commit()
        self.assertEqual(self.check(row)["material_transfer"]["reference_status"], "identical")
        self.assertEqual(self.check()["material_transfer"]["reference_status"], "unknown")
        self.write("skills/guide/references/example.md", "")
        self.commit()
        row["assets"].extend(f"refs/{i}.txt" for i in range(300))
        row["assets"].append("../not-a-local-asset")
        transfer = self.check(row)["material_transfer"]
        self.assertEqual(transfer["reference_status"], "empty")
        self.assertEqual(transfer["total"], 301)
        self.assertTrue(transfer["truncated"])
        self.assertEqual(len(transfer["unknown"]), 256)
        self.assertNotIn("not-a-local-asset", str(transfer))
