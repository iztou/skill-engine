"""Subtasks are separate requested outcomes, never incidental subjects."""
from concurrent.futures import ThreadPoolExecutor
import json
from unittest import TestCase
from unittest.mock import patch

from skill_engine import cooperation as api
from skill_engine.choice_usage import confirm_read
from skill_engine.usage import confirm
from test_cooperation import host, library


class Tasks(TestCase):
    def setUp(self):
        self.s = host(self)
        self.events = self.s.workspace.events
        library(self.s.home, **{
            "code-reviewer": "Review this patch.", "rust-port":"Rust library",
            "email-drafter":"Business mail", "meeting-notes":"Minutes", "project-planner":"Plan it",
            "using-git-worktrees":"Another checkout", "deploy-to-vercel":"Deploy here",
        })

    def ask(self, query, **kw):
        return api.offer(self.s, query, can_choose=True, **kw)

    def test_task_pair_and_no_phantom_background(self):
        for q, names in [
            ("起草致歉邮件，然后把 C 程序移植到 Rust", ["email-drafter","rust-port"]),
            ("Write a customer email and independently review a patch", ["email-drafter","code-reviewer"]),
            ("先整理会议纪要，再独立做项目规划，另写一封邮件", ["meeting-notes","project-planner","email-drafter"]),
            ("把讨论项目规划的发言整理成会议纪要", ["meeting-notes"]),
            ("请写一封客户邮件，主题是 Git worktree 如何管理。", ["email-drafter"]),
            ("Draft an email about our code review", ["email-drafter"]),
            ("不要发邮件，整理会议纪要", ["meeting-notes"]),
            ("Review a patch, then prepare meeting minutes", ["code-reviewer","meeting-notes"]),
            ("请起草一封邮件。同时再帮忙写封邮件。", ["email-drafter"]),
            ("保留本地改动另建一棵 Git worktree，并把前端部署到 Vercel", ["using-git-worktrees","deploy-to-vercel"]),
        ]:
            with self.subTest(q=q):
                r = self.ask(q)
                self.assertEqual([c["skill"] for g in r["groups"] for c in g["candidates"]], names)
                self.assertEqual(len(r["groups"]), len(names))

    def test_one_blocked_one_independent_and_unknown_reader(self):
        self.s.workspace.change("sample", 0, changes={"rust-port":"disabled"})
        r = api.offer(self.s, "把 Java 模块移植到 Rust，另写一封邮件")
        self.assertEqual([g["decision"] for g in r["groups"]], ["blocked","select"])
        self.assertNotIn("rust-port",json.dumps(r))
        self.assertIn("Business mail",r["context"])
        r = api.offer(self.s, "Select coating-check or foil-check. Also write a customer email.")
        self.assertIn("Business mail",r["context"])
        self.assertNotIn("foil-check",json.dumps(r))

    def test_log_sums_and_receipt_evidence(self):
        self.enterContext(patch.dict("os.environ", HOME=str(self.s.home), CODEX_HOME=str(self.s.home/".codex")))
        self.s.source, self.s.agent = "desktop", "codex"
        turn = "7"*32
        r = self.ask("Write a letter via email and review my code",turn=turn)
        self.assertEqual(len(r["groups"]),2)
        self.assertEqual(sum(g["bytes"] for g in r["groups"]),len(r["context"].encode()))
        totals = self.events.stats()["cooperation"]
        self.assertEqual((totals["requests"],totals["tasks"],totals["selected"]), (1,2,2))
        self.assertEqual(totals["pending_bytes"], r["bytes"])
        self.assertFalse(confirm(self.events.path,turn,r["bytes"]-1))
        self.assertTrue(confirm(self.events.path,turn,r["bytes"]))
        self.assertFalse(confirm(self.events.path,turn,r["bytes"]))
        self.assertEqual(self.events.stats()["cooperation"]["verified_bytes"], r["bytes"])
        self.assertEqual(self.events.page(loading="cooperative")["total"],1)
        self.assertEqual(self.events.page(skill="email-drafter")["total"],1)
        self.assertEqual(self.events.stats(skill="code-reviewer")["total"],1)

    def test_only_the_scoped_child_receives_feedback(self):
        from skill_engine.choice_usage import feedback
        self.ask("Write a letter via email and review my code")
        row, = self.events.page()["items"]
        data = dict(agent="sample",id=row["id"],task="t2",slot=1,label="wrong")
        for bad in (dict(slot=2), dict(agent="pi"), dict(task="t9"), dict(note="do not persist"),dict(label="custom")):
            with self.assertRaises(ValueError):
                feedback(self.events,{**data, **bad})
        feedback(self.events,data)
        r = self.events.page()["items"][0]
        self.assertEqual([g["candidates"][0]["feedback"] for g in r["cooperation"]["groups"]],["","wrong"])
        self.assertFalse(r["feedback"])

    def test_missing_body_and_stale_choices_are_visible_in_history(self):
        r = self.ask("Would coating-check or foil-check help?")
        c = r["groups"][0]["candidates"][0]
        self.s.workspace.change("sample", 0, changes={c["skill"]:"disabled"})
        with self.assertRaises(PermissionError):
            api.choose(self.s,c["reference"])
        self.assertEqual(self.events.page()["items"][0]["cooperation"]["blocked"],1)
        self.assertFalse(self.events.stats()["cooperation"]["selected"])

    def test_task_limit_is_explicit_and_the_last_task_is_not_folded_in(self):
        r = self.ask("Use foil-check, then use coating-check, then write an email, "
                     "then review a patch, then prepare meeting minutes")
        self.assertEqual(r["omitted"],1)
        self.assertNotIn("meeting-notes",json.dumps(r))
        self.assertEqual(self.events.page()["items"][0]["cooperation"]["omitted"],1)

    def test_shared_constraints_do_not_create_extra_targets(self):
        r = self.ask("第一项给客户写邮件；第二项整理会议纪要。两项都用简短中文。")
        self.assertEqual([g["candidates"][0]["skill"] for g in r["groups"]],["email-drafter","meeting-notes"])
        r = self.ask("Write an email about A and prepare minutes for B; do not review code.")
        self.assertEqual([g["candidates"][0]["skill"] for g in r["groups"]],["email-drafter","meeting-notes"])

    def test_alternative_details_of_one_guide_are_not_independent_goals(self):
        from skill_engine.retrieval import routing_profile
        from skill_engine.subtasks import split
        with routing_profile("next"):
            for query in ("coating-check 是验证温度或色差？给我解释 coating-check 的检验范围。",
                          "Does foil-check cover thickness or width? Which units does foil-check use?"):
                with self.subTest(query=query):
                    self.assertEqual(len(split(self.s.router(),query)),1)
                    self.assertNotEqual(self.s.call("route",dict(query=query))["reason"],"independent_tasks")

    def test_no_silent_truncation_and_budget_tied_to_request(self):
        large = "\n\n".join(f"## Stage {i}\n" + ("物料表" * 300) + f"\nEND {i}" for i in range(9))
        library(self.s.home, **{"coating-check":large,"foil-check":large})
        r = self.ask("Use coating-check and separately use foil-check.")
        self.assertLessEqual(r["bytes"],6000)
        self.assertEqual(len(r["groups"]),2)
        self.assertTrue(all(g["limited"] for g in r["groups"]))
        refs = [g["candidates"][0]["reference"] for g in r["groups"]]
        with ThreadPoolExecutor(max_workers=3) as pool:
            replies = list(pool.map(lambda p: api.choose(self.s, refs[p%2], str(p)), range(2,10)))
        total = sum(len(a["context"].encode()) for a in replies)
        self.assertGreater(total,9000)
        self.assertLessEqual(total,12000)
        self.assertIn("budget",[a["status"] for a in replies])
        for n, reply in enumerate(replies,2):
            if reply["context"]:
                self.assertIn(f"END {n-1}", reply["context"])
                self.assertTrue(confirm_read(self.events.path, reply["receipt"], reply["context"]))
        stats = self.events.stats()["cooperation"]
        self.assertEqual((stats["requests"],stats["verified_bytes"],stats["extra_bytes"]),(1,total,total))
        self.assertGreater(stats["budget_limited"], 0)

    def test_out_of_order_index_page_and_start_do_not_repeat_a_page(self):
        library(self.s.home, **{"foil-check": "# A\n" + ("物料" * 400) + "\n\n# B\n" + "z"*2300})
        r = self.ask("foil-check",budget=650)
        self.assertFalse(r["groups"][0]["parts"])
        ref = r["groups"][0]["candidates"][0]["reference"]
        self.assertTrue(api.choose(self.s,ref,"index")["context"])
        page = api.choose(self.s,ref,"1")
        self.assertTrue(page["context"])
        for part in ("start","index:1","1"):
            repeat = api.choose(self.s,ref,part)
            self.assertEqual(repeat["status"], "duplicate")
            self.assertEqual(repeat["remaining"], page["remaining"])
        self.assertEqual(self.events.stats()["cooperation"]["read_count"],2)
