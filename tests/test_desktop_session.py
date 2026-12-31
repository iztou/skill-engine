"""Only opted-in test threads can share the local chooser with a trusted desktop hook."""
from copy import copy
import os
from pathlib import Path
import unittest

from test_cooperation import host
from skill_engine.desktop import route_text
from skill_engine import local_ipc


class Desktop(unittest.TestCase):
    def setUp(self):
        from skill_engine import desktop_session
        self.bridge = desktop_session
        self.s = host(self)
        self.root = self.s.home.parent
        self.s.source = "desktop"
        self.s.agent = "codex"
        self.s.project = self.root

    def test_reader_describes_the_negotiated_guide_boundary(self):
        choose, decline = self.bridge.definitions()
        self.assertEqual((choose["name"], decline["name"]), ("skill_choose", "skill_decline"))
        self.assertIn("explicitly offered for this task", choose["description"])
        self.assertIn("non-skill resources", choose["description"])
        self.assertEqual(set(choose["inputSchema"]["properties"]), {"reference", "part"})

    def test_scope_cleared_even_when_model_turn_fails(self):
        client = self.bridge.create_slot(self.root)
        self.assertEqual(local_ipc.session_root(self.root,"id"),self.root)
        with self.assertRaises(TimeoutError):
            with self.bridge.bind(self.root,client,"id"):
                self.assertEqual(local_ipc.session_root(self.root,"id"),client)
                self.assertEqual(local_ipc.session_root(self.root,"another"),self.root)
                self.assertEqual(local_ipc.session_root(self.root,None),self.root)
                raise TimeoutError()
        self.assertEqual(local_ipc.session_root(self.root,"id"),self.root)

    def test_reader_scope_and_verification(self):
        self.enterContext(unittest.mock.patch.dict(os.environ, HOME=str(self.s.home),CODEX_HOME=str(self.s.home/".codex")))
        s = self.bridge.connect(self.s,"test-thread")
        self.assertIsNone(route_text(s,"<user_confirmation>coating-check</user_confirmation>",str(self.root)))
        prompt = "Use coating-check or foil-check?"
        result = route_text(s,prompt,str(self.root),delivery="a"*32)
        import re
        context = result["hookSpecificOutput"]["additionalContext"]
        refs = re.findall(r"c2-[0-9a-f]{48}",context)
        self.assertEqual(len(refs),2)
        second = self.bridge.connect(copy(self.s),"another-thread")
        with self.assertRaises(PermissionError):
            self.bridge.select(second,"skill_choose",{"reference":refs[0],"part":"start"})
        answer = self.bridge.select(s,"skill_choose",{"reference":refs[0],"part":"start"})
        self.assertIn("PRIVATE BODY",answer["context"])
        self.assertIn("receipt",answer)
        with self.assertRaises(PermissionError):
            self.bridge.select(s,"skill_load",{"name":"foil-check"})
        with self.assertRaises(PermissionError):
            self.bridge.select(s,"skill_choose",{"reference":refs[1]})

    def test_same_binding_cannot_be_overwritten(self):
        slot = self.bridge.create_slot(self.root)
        with self.bridge.bind(self.root,slot,"scope"):
            with self.assertRaises(FileExistsError), self.bridge.bind(self.root,slot,"scope"):
                self.fail("unexpected second binding")
            self.assertEqual(local_ipc.session_root(self.root,"scope"),slot)

    def test_scope_rejects_an_unmanaged_target(self):
        with self.assertRaises((PermissionError,ValueError)), self.bridge.bind(self.root,Path("/tmp"),"id"):
            self.fail("unmanaged destination")
