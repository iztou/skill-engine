"""End-to-end local tests of return bytes and PostToolUse receipts, without a running app."""
import json
import re
import unittest

import test_console
from skill_engine.desktop import route_text
from skill_engine.hooks import Context
from skill_engine.receipts import observe
from skill_engine.sections import body_of, read_section
from skill_engine.service import Service
from skill_engine.usage import confirm
from skill_engine.workspace import Workspace


class DeliveryTests(unittest.TestCase):
    setUp = test_console.ConsoleTests.setUp

    def start(self):
        self.store = Workspace(self.home / ".console")
        self.store.register("codex")
        self.store.change("codex", 0, changes={"modeldial":"on_demand"})
        self.live = Service(self.home, "codex", workspace=self.store, source="desktop")
        self.file = self.home / "skills/modeldial/SKILL.md"
        self.file.write_text("---\nname: modeldial\ndescription: hidden\n---\n# Help\n\n" +
                             "## Schedule\n🧭 每日核验。\n\n" * 600 + "## 最后\n秘密片段\n")
        self.events = self.store.events

    def route(self, delivery=None):
        context = route_text(self.live, "modeldial", str(self.home), delivery=delivery)
        return context["hookSpecificOutput"]["additionalContext"]

    def read(self, ref, part):
        return read_section(ref, part, home=self.home, workspace=self.store.root, project=self.home)

    def message(self, ref, part, call="tool A"):
        return dict(cwd=str(self.home), tool_use_id=call, hook_event_name="PostToolUse", tool_name="Bash",
                    tool_input=dict(command=f"{self.home}/engine section {ref} {part}"),
                    tool_response=self.read(ref, part))

    def trace(self, context):
        return re.search(r"engine section ([0-9a-f]{64}) N", context)[1]

    def send(self, message):
        return observe(message, self.home, self.home)

    def test_injection_ack_and_byte_counts(self):
        self.start()
        context = self.route("1"*32)
        ref = self.trace(context)
        self.assertFalse(self.events.page(loading="measured")["items"])
        msg = self.message(ref, "3")
        self.assertFalse(self.send(msg))
        self.assertFalse(confirm(self.events.path, "2"*32, len(context.encode())))
        self.assertFalse(confirm(self.events.path, "1"*32, len(context)))
        self.assertTrue(confirm(self.events.path, "1"*32, len(context.encode())))
        self.assertFalse(confirm(self.events.path, "1"*32, len(context.encode())))
        self.assertEqual(self.send(msg), 1)
        self.send(msg)
        u = self.events.page(loading="extra")["items"][0]["usage"]
        body = body_of(self.file.read_text())
        self.assertEqual(u["source_bytes"], self.file.stat().st_size)
        self.assertEqual(u["initial_parts"], [int(i) for i in re.findall(r"(?m)^\[(\d+)/\d+", context)])
        self.assertEqual(u["baseline_bytes"], len("".join(Context.frame("modeldial", body)).encode()))
        self.assertEqual(u["injected_bytes"], len(context.encode()))
        self.assertEqual(u["legacy_bytes"], len(Context(None, budget=12000).render({}, "modeldial", body)["context"].encode()))
        self.assertEqual(u["extra_count"], 1)
        self.assertEqual(u["extra_bytes"], len(msg["tool_response"].encode()))
        self.assertEqual(u["saved_bytes"], u["baseline_bytes"]-len(context.encode())-u["extra_bytes"])
        self.assertEqual(self.events.stats()["total"], 1)
        for payload in (self.events.path.read_bytes(), json.dumps(self.events.page(), ensure_ascii=False).encode()):
            for val in ("秘密片段", "tool A", ref, "Schedule", str(self.home)):
                self.assertNotIn(val.encode(), payload)

    def test_different_routes_identical_skill_and_joined_commands(self):
        self.start()
        ref1, ref2 = self.trace(self.route()), self.trace(self.route())
        self.assertNotEqual(ref1, ref2)
        self.assertEqual(ref1[:40], ref2[:40])
        a, b = self.message(ref1,"1"), self.message(ref1, "index:4")
        a["tool_input"]["command"] += " && " + b["tool_input"]["command"]
        a["tool_response"] += b["tool_response"]
        self.assertEqual(self.send(a), 2)
        c = self.message(ref1, "1", call="next")
        c["tool_input"]["command"] = f"./engine section {ref1} 1"
        self.send(c)
        new, old = self.events.page()["items"]
        self.assertEqual(new["usage"]["reads"], [])
        self.assertEqual([r["part"] for r in old["usage"]["reads"]], ["1","index:4","1"])
        self.assertEqual(self.events.page(loading="segmented")["total"], 2)
        self.assertEqual(self.events.page(loading="extra")["total"], 1)
        self.assertEqual(self.events.page(loading="full")["total"], 0)
        self.assertEqual(self.events.stats(skill="missing")["usage"]["count"], 0)

    def test_no_false_positive_or_stale_marker(self):
        self.start()
        trace = self.trace(self.route())
        m = self.message(trace, "2")
        cmd = m["tool_input"]["command"]
        for bad in (dict(tool_name="Write"),dict(hook_event_name="PreToolUse"),
                    dict(tool_response="not found"), dict(tool_response=m["tool_response"][:10]),
                    dict(tool_input={"command":f"echo '{cmd}'"}),
                    dict(tool_input={"command":cmd.replace(str(self.home),"/other")}),
                    dict(tool_input={"command":cmd.replace(trace,trace[:40])}),
                    dict(tool_input={"command":cmd.replace(trace,trace[:40]+"f"*24)})):
            self.assertFalse(self.send(dict(m, **bad)))
        self.store.change("codex",1,enabled=False)
        self.assertFalse(self.send(m))
        self.assertEqual(self.events.stats()["usage"]["extra_count"], 0)

    def test_full_and_failed_delivery_are_distinct(self):
        self.start()
        self.file.write_text("---\nname: modeldial\n---\n# 简介\n正确率")
        ctx = self.route("8"*32)
        self.assertNotIn("engine section", ctx)
        self.assertEqual(self.events.page(loading="unmeasured")["total"], 1)
        self.assertIsNone(self.events.stats()["usage"]["saved_pct"])
        self.assertTrue(confirm(self.events.path, "8"*32, len(ctx.encode())))
        u = self.events.page(loading="full")["items"][0]["usage"]
        self.assertEqual(u["saved_bytes"],0)
        self.assertEqual(u["total_bytes"],len(ctx.encode()))
        self.assertGreater(u["injected_bytes"],u["source_bytes"])
        self.assertEqual(self.events.stats()["usage"]["unmeasured"],0)

    def test_follow_up_links_only_to_exact_turn(self):
        from skill_engine.local_ipc import turn_key
        self.start()
        ref = self.trace(self.route())
        parent = self.events.page()["items"][0]["id"]
        message = dict(self.message(ref, "2"), session_id="private-thread", turn_id="private-turn")
        link = turn_key(message)
        follow = self.events.add("codex", "desktop", dict(decision="none"), 1, "question", turn=link)
        unrelated = self.events.add("codex", "desktop", dict(decision="none"), 1, "parallel",
                                    turn=turn_key(dict(message, session_id="another")))
        for _ in range(2):
            self.send(message)
        r = self.events.detail(parent)[0]["usage"]["reads"]
        self.assertEqual([x["turn_event"] for x in r], [follow])
        self.assertNotIn("continued", self.events.detail(unrelated)[0])
        trace = self.events.detail(follow)[0]
        self.assertNotIn("usage", trace)
        self.assertEqual(trace["continued"], [dict(event_id=parent, part="2", skill="modeldial",
                                                   label="", bytes=len(message["tool_response"].encode()))])
        self.assertEqual(self.events.stats()["usage"]["extra_count"], 1)
        self.assertEqual(self.events.stats()["total"], 3)
        for v in (link, "private-thread", "private-turn"):
            self.assertNotIn(v.encode(), self.events.path.read_bytes())
        # Ambiguous turn IDs keep the original receipt but cannot link to a guessed follow-up.
        self.events.add("codex", "desktop", dict(decision="none"), 1, "duplicate", turn=link)
        self.send(dict(message, tool_use_id="second"))
        self.assertIsNone(self.events.detail(parent)[0]["usage"]["reads"][-1]["turn_event"])

    def test_live_titles_recheck_policy_and_version(self):
        from skill_engine.console import Console
        self.start()
        self.args.workspace = self.store.root
        console = Console(self.args)
        ref = self.trace(self.route())
        self.send(self.message(ref, "3"))
        row = self.events.page()["items"][0]
        def titles():
            return console.call("record", {"id":row["id"]})["usage"]["titles"]
        self.assertNotIn("titles", row["usage"])
        self.assertIn("3", titles())
        self.assertEqual(set(titles()), {str(x) for x in row["usage"]["initial_parts"]} | {"3"})
        before = self.file.read_bytes()
        self.file.write_bytes(before.replace(b"Schedule", b"Modified"))
        self.assertEqual(titles(), {})
        self.file.write_bytes(before)
        self.assertIn("3", titles())
        self.store.change("codex", 1, enabled=False)
        self.assertEqual(titles(), {})
        self.assertEqual(self.events.page()["items"][0]["usage"]["extra_count"], 1)

    def test_unrelated_bash_commands_and_invalid_ids(self):
        from skill_engine.local_ipc import turn_key
        self.start()
        ref = self.trace(self.route())
        m = self.message(ref, "2")
        for cmd in ("git status", f"/another/engine section {ref} 2", f"echo {ref} 2",
                    f"{self.home}/engine section {ref} 3", f"{self.home}/engine section {ref} 2 >file"):
            self.assertEqual(self.send(dict(m, tool_input={"command":cmd})), 0)
        for pair in (("a", ""), (None, "b"), (1, "b"), ("a", "b\0c"), ("x"*257, "b")):
            self.assertIsNone(turn_key(dict(zip(("session_id", "turn_id"), pair))))
        self.assertEqual(self.events.stats()["usage"]["extra_count"], 0)
