"""Capability handshakes, CLI and staged generic host. No client config change."""
import json
import os
import subprocess
import sys
from time import time
from unittest import TestCase
from unittest.mock import patch

from test_cooperation import host


class Probe(TestCase):
    def setUp(self):
        self.s = host(self)
        self.q = "Should we use coating-check or foil-check?"
        self.opts = ["--agent","sample","--home",str(self.s.home),"--workspace",str(self.s.workspace.root)]

    def test_probe_expiry_and_scope(self):
        from skill_engine.negotiation import Gateway
        reader = Gateway(self.s)
        start = reader.call("probe",{})
        proof = reader.call("choose",{"reference":start["reference"]})["proof"]
        with self.assertRaises(PermissionError):
            reader.call("choose",{"reference":start["reference"]})
        args = {"query":self.q,"proof":proof}
        self.assertFalse(reader.call("offer",{"query":self.q})["context"])
        selection = reader.call("offer",args)
        self.assertIn("c2-",selection["context"])
        with self.assertRaises(ValueError):
            reader.call("offer", dict(args,agent="codex"))
        with self.assertRaises(PermissionError):
            Gateway(self.s,allow=["foil-check"]).call("offer",args)
        with patch("time.time",return_value=time()+1200), self.assertRaises(PermissionError):
            reader.call("offer",args)
        self.assertEqual(self.s.workspace.events.page()["total"],2)

    def command(self,*argv,**kw):
        return subprocess.run([sys.executable,"-B","-m","skill_engine",*argv],
                              capture_output=True,text=True,check=True,**kw).stdout

    def test_cli_offer_and_choose(self):
        ref = json.loads(self.command("probe",*self.opts))["reference"]
        proof = json.loads(self.command("choose",ref,"start",*self.opts))["proof"]
        r = json.loads(self.command("offer",self.q,"--proof",proof,*self.opts))
        ref = r["groups"][0]["candidates"][0]["reference"]
        result = json.loads(self.command("choose",ref,"start",*self.opts))
        self.assertIn("PRIVATE BODY",result["context"])

    def test_staged_generic_filter_has_no_implicit_authority(self):
        out = self.s.home.parent/"test adapter"
        self.command("connect","--cooperative","--out",str(out),*self.opts)
        wrapper = out/"sample-choice"
        env = dict(os.environ,SKILL_ENGINE_READER_PROOF="")
        empty = subprocess.check_output([out/"sample-filter"],env=env,text=True,input=self.q)
        self.assertEqual(empty,self.q)
        ref = json.loads(subprocess.check_output([wrapper,"probe"]))["reference"]
        env["SKILL_ENGINE_READER_PROOF"] = json.loads(subprocess.check_output([wrapper,ref,"start"]))["proof"]
        result = subprocess.check_output([out/"sample-filter"],env=env,text=True,input=self.q)
        self.assertIn(str(wrapper),result)
        self.assertNotIn("PRIVATE BODY",result)
