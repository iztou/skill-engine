"""Console registration, policy, request isolation and follow-up reads."""
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch

import test_console
import test_registry
from skill_engine.hooks import Context
from skill_engine.service import Service
from skill_engine.workspace import Workspace
from skill_engine.variants import available


class VariantTests(unittest.TestCase):
    post = test_registry.RegistryTests.post
    setUp = test_console.ConsoleTests.setUp

    def fixture(self, manual=False):
        self.paths = []
        for folder, label in (("grok-bot", "Grok Bot"), ("hermes-agent", "Hermes Agent")):
            path = self.home/"Applications/OpenBot.app/Contents/Resources/agent-import"/folder
            path.mkdir(parents=True)
            header = "disable-model-invocation: true\n" if manual and self.paths else ""
            (path/"SKILL.md").write_text("---\nname: openbot-export\n"+header+"---\n# Export "+label)
            (path/"ref.md").write_text(label)
            self.paths.append(path)
        self.live = Service(self.home, "codex", workspace=Workspace(self.work))
        scan = self.post("discover",agent="codex")
        return dict(agent="codex", revision=scan["revision"], priority=0, dynamic=True,
                    ids=[i["id"] for i in scan["items"] if i["name"]=="openbot-export"])

    def register(self):
        payload = self.fixture()
        before = self.post("import_preview", **payload)
        self.post("import_save", **payload, token=before["token"])

    def test_explicit_registration_only(self):
        payload = self.fixture()
        self.post("import_preview",400,**dict(payload,dynamic=True,ids=payload["ids"][:1]))
        self.post("import_preview",400,**{k:v for k,v in payload.items() if k!="dynamic"})
        trial = {k:payload[k] for k in ("agent","ids","revision")}
        r = self.post("trial", **trial, query="导出 Hermes")
        self.assertEqual(r["implementation"]["label"],"迁移 Hermes Agent")
        self.assertFalse((self.work/"sources.toml").exists())
        self.post("trial",400,**trial,query="导出",capabilities=["../../tool"])
        self.post("trial",400,**trial,query="导出",path=str(self.paths[0]))
        a = self.post("import_preview", **payload)
        (self.paths[1]/"SKILL.md").write_text("---\nname: openbot-export\n---\nNew version")
        self.post("import_save",409,**payload,token=a["token"])

    def test_manual_invocation_excluded(self):
        p = self.fixture(True)
        self.post("import_preview",400,**p)

    def test_end_to_end_switch_and_follow_up(self):
        self.register()
        grok = "把 Grok Bot 助手迁移到 OpenBot"
        hermes = "把 Hermes Agent 导入到 OpenBot"
        def call(query):
            return self.live.call("route",dict(query=query,read=True))
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(call,[grok,hermes]*3))
        for i,r in enumerate(results):
            self.assertEqual(r["document"]["source"],str(self.paths[i%2]/"SKILL.md"))
        key=results[0]["implementation"]["id"]
        p=dict(name="openbot-export",file="ref.md",implementation_id=key)
        self.assertEqual(self.live.call("load",dict(p,query=grok))["document"]["content"],"Grok Bot")
        with self.assertRaises(PermissionError):
            self.live.call("load",dict(p,query=hermes))
        with self.assertRaises(PermissionError):
            self.live.call("load",dict(name="openbot-export"))
        self.assertIn("Hermes Agent",Context(self.live).lookup(hermes)["context"])
        self.assertEqual(self.post("discover",agent="codex")["stats"]["dynamic_groups"],0)
        self.assertEqual(self.post("skills",agent="codex")["items"][-1]["origin"]["kind"],"dynamic")
        self.assertEqual(self.post("debug",agent="pi",query=grok)["decision"],"none")
        self.assertNotIn("document",call("把 Hermes 和 Grok 都迁移到 OpenBot"))
        self.assertNotIn("document",call("不要把 Grok 迁移到 OpenBot"))
        self.assertNotIn("document",call("把 Grok 迁移到 OpenBot，同时用 Vue Router 配置路由守卫"))

    def test_disable_and_update_fail_closed(self):
        self.register()
        query="把 Grok Bot 迁移到 OpenBot"
        self.post("rules",agent="codex",revision=0,changes={"openbot-export":"disabled"})
        self.assertEqual(self.live.call("route",dict(query=query,read=True))["decision"],"blocked")
        self.post("rules",agent="codex",revision=1,changes={"openbot-export":"on_demand"})
        (self.paths[0]/"SKILL.md").write_text("---\nname: openbot-export\n---\n# Grok Bot changed")
        self.assertNotIn("document",self.live.call("route",dict(query=query,read=True)))
        with self.assertRaises(PermissionError):
            self.live.call("load",dict(name="openbot-export",query=query))

    def test_only_remove_whole_group(self):
        self.register()
        registry=self.post("registry")
        entry=registry["entries"][0]
        self.assertTrue(entry["dynamic"])
        p=dict(id=entry["id"],revision=registry["revision"])
        self.post("source_preview",400,op="edit",**p,entry={})
        a=self.post("source_preview",op="delete",**p)
        self.post("source_save",op="delete",**p,token=a["token"])
        self.assertFalse(self.post("registry")["entries"])
        self.assertTrue(all((k/"SKILL.md").exists() for k in self.paths))

    def test_capability_gate_and_host(self):
        for app,marker in [("TencentDocs","openpyxl 直写"), ("WorkBuddy","sheet-agent")]:
            base=self.home/"Applications"/(app+".app")/"Contents/Resources/skills/sheet"
            base.mkdir(parents=True)
            (base/"SKILL.md").write_text("---\nname: tencent-docs-sheet-generation\n---\n"+marker)
        for agent in ("codex","workbuddy"):
            if agent=="workbuddy":
                self.post("add",agent=agent)
            scan=self.post("discover",agent=agent)
            p=dict(agent=agent,revision=scan["revision"],priority=0,dynamic=True,
                   ids=[i["id"] for i in scan["items"] if i["name"]=="tencent-docs-sheet-generation"])
            token=self.post("import_preview",**p)["token"]
            self.post("import_save",**p,token=token)
        q="腾讯文档生成工作簿"
        def route(caps,query=q,agent="codex"):
            return self.post("debug",agent=agent,query=query,capabilities=caps,read=True)
        both=["openpyxl","sheet-agent"]
        self.assertEqual(route(both)["decision"],"ambiguous")
        self.assertEqual(route([])["decision"],"blocked")
        self.assertEqual(route(both,agent="workbuddy")["origin"]["provider"],"WorkBuddy")
        self.assertEqual(route(["openpyxl"])["origin"]["provider"],"TencentDocs")
        self.assertEqual(route(["sheet-agent"])["origin"]["provider"],"WorkBuddy")
        self.assertEqual(route(["sheet-agent"],q+"，不要用 sheet-agent")["decision"],"blocked")
        self.assertEqual(route(["sheet-agent"],q+"，用 openpyxl 直写")["decision"],"blocked")
        self.assertEqual(route(both,q+"，用 openpyxl 直写","workbuddy")["origin"]["provider"],"TencentDocs")
        with patch.dict("os.environ",{"SKILL_ENGINE_CAPABILITIES":"sheet-agent"}):
            self.assertIn("sheet-agent",available(None))
            self.assertFalse(available([]))
