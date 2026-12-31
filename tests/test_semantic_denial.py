"""Never substitute a different semantic hit for a protected strong task match."""

import unittest
from unittest.mock import patch

from skill_engine.core import Router, Skill, State


class Catalog:
    def __init__(self, name):
        self.skills = (Skill("specific", name), Skill("broad", "writing"))
        self.dynamic = {}

    def task_intents(self, query):
        return set()

    def implementation(self, uid, query, capabilities):
        return dict(status="unavailable"), None, None


class BroadSemantic:
    def similarities(self, skills, query):
        return {"broad": 0.78, "specific": 0.36}


class Restrictions(unittest.TestCase):
    def test_disabled_intent_cannot_fall_through_to_different_semantic_choice(self):
        for name, task in (
            ("email-drafter", "Compose a short business email to our vendor"),
            ("figma", "Inspect spacing for these Figma layers"),
            ("vite", "Configure Vite build settings"),
        ):
            with self.subTest(task=task), patch.dict("os.environ", {"SKILL_ENGINE_PROFILE": "stable"}):
                catalog = Catalog(name)
                state = lambda s: State("disabled" if s.name == name else "resident")
                r = Router(catalog, state, semantic=BroadSemantic())
                denied = r.route(task, read=True)
                self.assertEqual(denied["decision"], "blocked")
                self.assertNotIn("document", denied)
                self.assertNotIn("selected", denied)
                self.assertEqual(r.route("a broad literary task")["selected"], "writing")
                self.assertEqual(r.route("writing")["selected"], "writing")
                # No positive promotion when that protection does not apply.
                self.assertEqual(Router(catalog, semantic=BroadSemantic()).route(task)["selected"], "writing")

    def test_unavailable_implementation_prevents_unrelated_semantic_choice(self):
        catalog = Catalog("openbot-export")
        catalog.dynamic = {"specific": [object()]}
        with patch.dict("os.environ", {"SKILL_ENGINE_PROFILE": "stable"}):
            r = Router(catalog, semantic=BroadSemantic())
            self.assertEqual(r.route("Import a Hermes agent into OpenBot")["decision"], "blocked")
            self.assertEqual(r.route("只给译文，把 openbot 迁移翻译成英文")["decision"], "none")
