"""Feedback and administrative actions are local metadata, linked to one event or commit."""

import json
from contextlib import closing
from unittest import TestCase

import test_registry
import test_versions
from skill_engine.events import Events


class Observations(TestCase):
    setUp = test_registry.RegistryTests.setUp
    post = test_registry.RegistryTests.post
    source = test_registry.RegistryTests.source

    def event(self, source="cli", agent="generic", skill="modeldial"):
        result = dict(
            decision="select" if skill else "none",
            selected=skill,
            matches=[],
            reason="exact",
            document=dict(content="secret help body", bytes=9000),
        )
        return self.live.workspace.events.add(agent, source, result, 11, "secret request name")

    def test_feedback_labels_and_agent_bound_traffic_exclude_debug(self):
        i = self.event()
        j = self.event(agent="pi")
        debug = self.event("debug")
        missed = self.event(skill="")
        for name in ("correct", "wrong", "should_skip", ""):
            self.post("feedback", agent="generic", id=i, label=name)
            self.assertEqual(self.post("record", id=i)["feedback"], name)
        self.post("feedback", agent="generic", id=missed, label="missed", expected="modeldial")
        self.post("feedback", 400, agent="generic", id=i, label="wrong", expected="secret request name")
        self.post("feedback", 400, agent="generic", id=i, label="private", message="secret request name")
        self.post("feedback", 400, agent="generic", id=i, label="correct", message="secret request name")
        self.post("feedback", 400, agent="generic", id=j, label="correct")
        self.post("mark_traffic", 400, agent="generic", ids=[i, j], traffic="test")
        self.post("mark_traffic", 400, agent="generic", ids=[debug], traffic="normal")
        self.post("mark_traffic", 400, agent="generic", ids=[True], traffic="normal")
        self.assertEqual(self.post("record", id=i)["traffic"], "normal")
        self.assertEqual(self.post("record", id=debug)["traffic"], "debug")
        self.post("mark_traffic", agent="generic", ids=[i], traffic="test")
        self.assertEqual(self.post("records", traffic="test")["total"], 1)
        self.assertEqual(self.post("records", traffic="normal")["total"], 2)
        self.assertEqual(self.post("stats", traffic="normal")["total"], 2)
        self.assertEqual(self.post("stats", traffic="debug")["total"], 1)
        self.assertEqual(self.post("records", feedback="missed")["items"][0]["expected"], "modeldial")
        self.post("mark_traffic", agent="generic", ids=[i], traffic="normal")
        self.assertEqual(self.post("stats", agent="generic", traffic="normal")["total"], 2)
        with closing(self.live.workspace.events._connect()) as db, db:
            self.assertNotIn("secret", "\n".join(db.iterdump()))
            db.execute("DELETE FROM events")
            self.assertEqual(db.execute("SELECT count(*) FROM event_flags").fetchone()[0], 0)

    def test_prior_activity_does_not_silently_count_as_real_traffic(self):
        self.event()
        i = self.event("debug")
        with closing(self.live.workspace.events._connect()) as db, db:
            db.execute("DROP TABLE IF EXISTS event_flags")
        Events(self.work)
        self.assertEqual(self.post("stats", traffic="normal")["total"], 0)
        self.assertEqual(self.post("record", id=i)["traffic"], "debug")
        prior = self.post("records", traffic="unknown")["items"][0]
        self.post("mark_traffic", agent="generic", ids=[prior["id"]], traffic="normal")
        self.assertEqual(self.post("stats", traffic="normal")["total"], 1)
        Events(self.work)
        self.assertEqual(self.post("stats", traffic="normal")["total"], 1)

    def test_changes_log_only_successful_commits_without_paths_or_content(self):
        p = dict(op="add", revision=self.post("registry")["revision"], entry=self.first)
        v = self.post("source_preview", **p)
        self.assertEqual(self.post("audit")["items"], [])
        self.post("source_save", 409, **p, token="wrong")
        self.assertEqual(self.post("audit")["items"], [])
        self.post("source_save", **p, token=v["token"])
        self.post("rules", agent="generic", revision=0, changes={"modeldial": "disabled"})
        self.post("toggle", 409, agent="generic", revision=0, enabled=False)
        self.post("toggle", agent="generic", revision=1, enabled=False)
        logs = self.post("audit", agent="generic")["items"]
        self.assertEqual([i["action"] for i in logs], ["pause", "policy", "source_add"])
        self.assertEqual(logs[1]["target"], "modeldial")
        self.assertIn("disabled", logs[1]["detail"])
        self.assertEqual(self.post("audit", agent="codex")["items"], [])
        self.assertNotIn("private", json.dumps(logs))
        self.assertNotIn(str(self.home), json.dumps(logs))
        self.assertNotIn(v["token"], json.dumps(logs))
        self.post("audit", 400, limit=5000)


class RecoveryLog(TestCase):
    for method in ("setUp", "post", "fixture", "register", "begin", "record", "history", "apply", "preview"):
        locals()[method] = getattr(test_versions.Updates, method)

    def test_import_approval_rejection_and_recovery_log(self):
        self.begin()
        first = self.history()[0]["id"]
        self.guide.write_bytes(self.original + b"\nprivate diff")
        self.apply("reject")
        self.apply("accept")
        self.apply("rollback", version=first)
        rows = self.post("audit", agent="codex")["items"]
        self.assertEqual(
            [i["action"] for i in rows],
            ["version_rollback", "version_accept", "version_reject", "source_import"],
        )
        self.assertEqual(rows[-1]["count"], 2)
        self.assertTrue(all(i["revision"] for i in rows))
        self.assertNotIn("private diff", json.dumps(rows))
