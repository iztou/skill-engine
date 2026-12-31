"""Local Codex Desktop adapter. The standalone CLI gets an empty tool list."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from desktop_entry import is_desktop
from skill_engine.local_ipc import endpoint, exchange, VERSION
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

FLAG = ROOT / ".console/codex-desktop/hybrid.enabled"


def call(name, ticket, **args):
    if not FLAG.is_file():
        return "混合路由已停用。"
    try:
        return exchange(endpoint(ROOT), dict(v=VERSION, op="desktop_hybrid",
                        ticket=ticket, name=name, args=args), timeout=6)
    except (OSError, ValueError, RuntimeError):
        return "资料未返回，请核对当前回合的 ticket、引用及权限。不可改查其他本地索引。"


def search_skills(ticket: str, query: str) -> str:
    """Search the local skill library for a specific need using this turn's ticket."""
    return call("search_skills", ticket, query=query)


def load_skill(ticket: str, reference: str, focus: str = "", part: str = "", repeat: str = "") -> str:
    """Read a current candidate. Use focus for keywords, part for index or page number, repeat=yes to reread."""
    return call("load_skill", ticket, reference=reference, focus=focus, part=part, repeat=repeat)


if __name__ == "__main__":
    server = FastMCP("skill_engine_desktop")
    if is_desktop() and FLAG.is_file():
        annotations = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
        for func in (search_skills, load_skill):
            server.add_tool(func, annotations=annotations)
    server.run(transport="stdio")
