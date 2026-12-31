"""Replay the local, explicitly enabled 10-group Codex pilot without recording routes."""
from pathlib import Path
import json
import re
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skill_engine.hooks import Context
from skill_engine.sections import INITIAL_BYTES, PAGE_BYTES, body_of, initial, read_section, split_guide
from skill_engine.service import Service
from skill_engine.workspace import WorkspaceView

# Public product labels and synthetic requests, no installation paths or prompt logs.
CASES = [
    ("Warp 技能迭代", "为 Warp 新建技能并设计回归用例。"),
    ("Qwen Work 技能", "想在 QwenWork 里创建技能，该怎么组织目录？"),
    ("Cline / SoloEnt 技能", "给 Cline 写一份技能脚手架。"),
    ("双向文字排版", "做一份阿拉伯语双页电子指南。"),
    ("固定左侧封面", "排一版双页电子指南，封面在左。"),
    ("Open Design 工程适配", "使用现有设计令牌设计前端界面。"),
    ("Clacky 前端实现", "用 Clacky 完成前端视觉设计。"),
    ("Claude Code 品牌视觉", "围绕品牌视觉设计前端界面。"),
    ("编写项目交接文档", "当前会话要结束了，写一份 HANDOFF.md 方便接手。"),
    ("将成品交给下游应用", "把已验收的设计稿交付给下游应用，记录目标。"),
    ("Codex 宠物打包", "为 Codex 孵化桌面宠物。"),
    ("Open Design 宠物集成", "在 OpenDesign 里修复桌面宠物。"),
    ("键盘、滚轮与触摸导航", "为编辑风网页演示增加滚轮翻页。"),
    ("静态预览示例", "给我编辑风网页演示的静态示例。"),
    ("通用 MCP 服务开发", "使用 FastMCP 给订单查询写一个服务。"),
    ("DeepSeek TUI 配置与调试", "帮我在 DeepSeek TUI 配置MCP服务，检查 stdio 连接。"),
    ("迁移 Grok Bot", "帮我把 Grok Bot 里的助手迁移到 OpenBot，保留例程。"),
    ("迁移 Hermes Agent", "把 Hermes Agent 的记忆和定时任务导入 OpenBot。"),
    ("WorkBuddy 插件", "帮我为 WorkBuddy 创建插件。"),
    ("ZCode 插件", "给 ZCode 写一个插件脚手架。"),
    ("Qoder 插件", "在 Qoder 中开发插件。"),
    ("Qwen Work 插件", "生成 QwenWork 插件清单。"),
    ("DeepSeek 插件", "在 DeepSeek 里创建插件。"),
    ("项目入口 index.html", "做一个单文件网页原型，入口叫 index.html。"),
    ("按作品名输出 HTML", "把单文件网页原型按作品命名。"),
]


def replay(service, label, prompt):
    # Skip Service.call's event logger to keep the user's statistics clean.
    result = service._call("route", dict(query=prompt, limit=1, read=True))
    assert result["decision"] == "select" and result["origin"]["label"] == label, label
    body = body_of(result["document"]["content"])
    old = Context(None, budget=12000).render({}, result["selected"], body)
    usage = {}
    context = initial(service, result, prompt, ROOT / "engine", usage=usage)
    before, after = len(old["context"].encode()), len(context.encode())
    assert 0 < after <= min(before, INITIAL_BYTES)
    assert usage["injected_bytes"] == after and usage["legacy_bytes"] == before
    assert usage["baseline_bytes"] == len("".join(Context.frame(result["selected"], body)).encode())
    parts = 0
    if before <= INITIAL_BYTES:
        assert old["context"] == context and not usage["part_count"] and not usage["trace"]
    else:
        match = re.search(r"engine section ([0-9a-f]{64}) N", context)
        assert match and match[1] == usage["trace"], label
        pages = split_guide(body)
        assert "".join(page.text for page in pages) == body
        selected = [int(i) for i in re.findall(r"(?m)^\[(\d+)/\d+", context)]
        assert 1 <= len(selected) <= 2 and selected == usage["initial_parts"]
        assert usage["part_count"] == len(pages)
        for i, page in enumerate(pages, 1):
            assert len(page.text.encode()) <= PAGE_BYTES
            raw = read_section(match[1], str(i), home=service.home,
                               workspace=service.workspace.root, project=service.project)
            if i in selected:
                assert raw.rstrip() in context, (label, i)
            # No nested hook markers occur in this pilot dataset.
            assert raw.partition("\n")[2] == page.text, (label, i)
        parts = len(pages)
    return dict(old=before, sent=after, truncated=old["truncated"], parts=parts)


def totals(rows):
    before, after = (sum(r[k] for r in rows) for k in ("old", "sent"))
    return dict(guides=len(rows), pages=sum(r["parts"] for r in rows), old_bytes=before,
                first_bytes=after, previously_truncated=sum(r["truncated"] for r in rows),
                saved_percent=round((1-after/before)*100, 2) if before else 0)


if __name__ == "__main__":
    with TemporaryDirectory() as cache:
        service = Service(Path.home()/".skills-manager", "codex", model=ROOT/".models/mini",
                          cache=Path(cache), workspace=WorkspaceView(ROOT/".console"))
        service.project = ROOT
        rows = [replay(service, label, prompt) for label, prompt in CASES]
        print(json.dumps(dict(all=totals(rows), segmented=totals([r for r in rows if r["parts"]])),
                         indent=2))
