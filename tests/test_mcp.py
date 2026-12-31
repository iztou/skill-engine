"""Real SDK handshake and calls over a temporary stdio server, without registration."""

from importlib.util import find_spec
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest


@unittest.skipUnless(find_spec("mcp"), "optional MCP SDK not installed")
class MCPProtocolTests(unittest.TestCase):
    def test_stdio(self):
        import anyio

        with TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            base = home / "skills" / "modeldial"
            base.mkdir(parents=True)
            (base / "SKILL.md").write_text("第一行\n第二行\n", encoding="utf-8")
            db = sqlite3.connect(home / "skills-manager.db")
            try:
                db.executescript("""
                    CREATE TABLE skills (id,name,description,central_path,enabled,status);
                    CREATE TABLE skill_tags (skill_id,tag);
                    CREATE TABLE skill_targets (skill_id,tool,target_path,mode,status);
                """)
                db.execute("INSERT INTO skills VALUES ('uid','modeldial','test',?,1,'ok')", (str(base),))
                db.execute("INSERT INTO skills VALUES ('hid','hidden','private',?,0,'ok')", (str(base),))
                db.commit()
            finally:
                db.close()
            anyio.run(self._exercise, home)

    async def _exercise(self, home):
        import anyio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        params = StdioServerParameters(
            command=sys.executable,
            args=["-B", "-m", "skill_engine", "mcp", "--agent", "generic", "--home", str(home)],
            cwd=Path(__file__).resolve().parents[1],
            env={"HOME": str(home), "CODEX_HOME": str(home / ".codex")},
        )
        with anyio.fail_after(30):
            async with stdio_client(params) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    init = await session.initialize()
                    self.assertEqual(init.serverInfo.name, "skill-engine")
                    tools = (await session.list_tools()).tools
                    self.assertEqual({t.name for t in tools},
                                     {"skill_search", "skill_route", "skill_load", "skill_section", "skill_doctor"})
                    for t in tools:
                        self.assertFalse(t.inputSchema["additionalProperties"])
                        self.assertTrue(t.annotations.readOnlyHint)

                    async def ok(tool, **kwargs):
                        result = await session.call_tool(tool, kwargs)
                        self.assertFalse(result.isError, result.content)
                        self.assertEqual(json.loads(result.content[0].text), result.structuredContent)
                        self.assertEqual(result.structuredContent["agent"], "generic")
                        return result.structuredContent

                    found = await ok("skill_search", query="modeldial", limit=1)
                    self.assertEqual(found["matches"][0]["name"], "modeldial")
                    self.assertNotIn("document", found)
                    self.assertNotIn("document", await ok("skill_route", query="模型排名"))
                    routed = await ok("skill_route", query="模型排名", read=True)
                    self.assertEqual(routed["document"]["content"], "第一行\n第二行\n")
                    loaded = await ok("skill_load", name="uid", lines="2:2")
                    self.assertEqual(loaded["document"]["content"], "第二行\n")
                    guide = home / "skills/modeldial/SKILL.md"
                    guide.write_text("# Main\n"+"Unmodified.\n"*1200+"## Last\n末段")
                    segmented = await ok("skill_route", query="modeldial", segmented=True)
                    self.assertNotIn("document", segmented)
                    ref = segmented["section"]["reference"]
                    self.assertIn("skill_section", segmented["context"])
                    section = await ok("skill_section", reference=ref, part=str(segmented["section"]["count"]))
                    self.assertIn("末段",section["content"])
                    guide.write_text("changed")
                    for tool, kwargs in [
                        ("skill_section", {"reference":ref,"part":"1"}),
                        ("skill_section", {"reference":ref,"part":"1","agent":"pi"}),
                        ("skill_load", {"name": "hid"}),
                        ("skill_load", {"name": "uid", "file": "../other.md"}),
                        ("skill_route", {"query": "modeldial", "agent": "codex"}),
                        ("skill_route", {"query": "modeldial", "read": "false"}),
                        ("skill_search", {"query": "modeldial", "limit": 0}),
                        ("skill_doctor", {"policy": "override.toml"}),
                    ]:
                        error = await session.call_tool(tool, kwargs)
                        self.assertTrue(error.isError, (tool, kwargs))
                        self.assertNotIn(str(home), error.content[0].text)
                    self.assertEqual((await ok("skill_doctor"))["skills"], 2)
