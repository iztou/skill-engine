"""Public development checks. No holdout inputs or release-set tuning here."""

import unittest
from unittest.mock import patch
from skill_engine.core import Router, Skill, State


class Catalog:
    def __init__(self, *names):
        self.skills = [Skill(str(i), name) for i, name in enumerate(names)]


class Candidate(unittest.TestCase):
    def test_opt_in_preserves_stable_and_does_not_suppress_installed_skill(self):
        r = Router(Catalog("technical-writer", "vite", "data-analyst"))
        task = "Create a getting started guide for our SDK."
        with patch.dict("os.environ", {"SKILL_ENGINE_PROFILE": "stable"}):
            self.assertEqual(r.route(task)["decision"], "none")
        with patch.dict("os.environ", {"SKILL_ENGINE_PROFILE": "candidate"}):
            self.assertEqual(r.route(task)["selected"], "technical-writer")
            self.assertEqual(
                r.route("Query the average spend per account with SQL")["selected"], "data-analyst"
            )
            self.assertEqual(r.route("在 Vite 里配置开发服务器端口")["selected"], "vite")
            self.assertEqual(r.route("把「在 Vite 里配置开发服务器端口」翻译成英文")["decision"], "none")

    def test_negation_conflicting_tasks_and_review_priority(self):
        with patch.dict("os.environ", {"SKILL_ENGINE_PROFILE": "candidate"}):
            r = Router(
                Catalog(
                    "email-drafter",
                    "meeting-notes",
                    "project-planner",
                    "brainstorming",
                    "rust-port",
                    "deploy-to-vercel",
                    "code-reviewer",
                    "rust-review",
                )
            )
            self.assertEqual(r.route("别写邮件，整理周会纪要和待办")["selected"], "meeting-notes")
            self.assertEqual(r.route("整理这次头脑风暴的会议纪要")["selected"], "meeting-notes")
            self.assertEqual(r.route("Run a code review on this Rust module")["selected"], "rust-review")
            self.assertEqual(r.route("部署到 Vercel，另外用 Rust 移植这个类库")["decision"], "ambiguous")
            self.assertEqual(r.route("做项目规划，同时起草一封客户邮件")["decision"], "ambiguous")
            self.assertEqual(r.route("Translate the project roadmap into English")["decision"], "none")
            self.assertEqual(r.route("只改标点，原文是「请起草一封客户邮件」")["decision"], "none")

    def test_candidate_never_relaxes_policy_or_inserted_when_absent(self):
        def disabled(skill):
            return State("disabled", "policy")

        with patch.dict("os.environ", {"SKILL_ENGINE_PROFILE": "candidate"}):
            self.assertEqual(
                Router(Catalog("vite"), disabled).route("Configure Vite plugins")["decision"], "blocked"
            )
            r = Router(Catalog("meeting-notes"))
            self.assertEqual(
                r.route("Generate meeting minutes about Vite build options")["selected"], "meeting-notes"
            )
            self.assertEqual(r.route("Write a paragraph that rhymes with silver")["decision"], "none")
            self.assertEqual(r.route("meeting-notes")["reason"], "exact")
