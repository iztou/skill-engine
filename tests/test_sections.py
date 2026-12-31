"""Lossless Markdown pages and bounded Codex hook output, with no live service."""
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from skill_engine.desktop import route_text
from skill_engine.hooks import END, MARK
from skill_engine.sections import rank, split_guide


class GuidePages(unittest.TestCase):
    def check_pages(self, body):
        pages = list(split_guide(body))
        self.assertEqual("".join(page.text for page in pages), body)
        line = 1
        for page in pages:
            self.assertTrue(page.text)
            self.assertLessEqual(len(page.text.encode("utf-8")), 3000)
            self.assertIsInstance(page.title, str)
            self.assertEqual(page.start, line)
            line += page.text.count("\n")
        return pages

    def test_empty_and_whitespace_only(self):
        self.assertFalse(self.check_pages(""))
        self.check_pages("  \n\n\t\r\n")

    def test_utf8_edges_and_no_trailing_newline(self):
        for size in (2999, 3000, 3001, 5999, 6000, 6001):
            with self.subTest(size=size):
                body = "🪴" * (size // 4) + "a" * (size % 4)
                pages = self.check_pages(body)
                if size > 3000:
                    self.assertGreater(len(pages), 1)

    def test_giant_line_in_the_middle_of_a_document(self):
        pages = self.check_pages("# 首页\n\n" + ("آسيا🍋漢字e\u0301" * 3500) + "\n\n## End\n終")
        self.assertGreater(len(pages), 10)
        self.assertGreater(sum(p.start == 3 for p in pages), 1)

    def test_long_paragraph_and_repeated_headings_with_crlf(self):
        part = "## 验证 / Validation\r\n" + "每次验证时保留原始空白。  \r\n" * 280
        pages = self.check_pages(part + "\r\n" + part + "\r\n最终检查")
        self.assertGreater(len(pages), 4)
        self.assertTrue(any("验证" in p.title for p in pages))

    def test_short_fence_moves_intact_and_ignores_fake_headings(self):
        for marker in ("```", "~~~", "````"):
            with self.subTest(marker=marker):
                inside = "```\n" if marker == "````" else ""
                fence = (marker + "markdown\n" + inside + "# Fake heading\n\n"
                         + "## Another decoy\n" + "print('demo')\n" * 44 + marker + "\n")
                body = "# Real heading\n\n" + "a" * 2590 + "\n\n" + fence + "\n## Next\n" + "b" * 2490
                pages = self.check_pages(body)
                self.assertTrue(any(fence in page.text for page in pages))
                for page in pages:
                    self.assertNotIn("Fake heading", page.title)
                    self.assertNotIn("Another decoy", page.title)

    def test_oversized_fence_does_not_create_sections_from_code(self):
        body = "## Example\n~~~md\n" + "# Never an actual heading\n" * 520 + "~~~\n## Closing\nEnd\n"
        pages = self.check_pages(body)
        self.assertFalse(any("Never an actual heading" in p.title for p in pages))

    def test_blank_lines_survive_between_sections(self):
        first, second = "甲" * 700, "乙" * 650
        pages = self.check_pages("# 前言\n" + first + "\n\n## 细节\n\n" + second + "\n\n")
        self.assertTrue(any(first in p.text for p in pages))
        self.assertTrue(any(second in p.text for p in pages))

    def test_page_numbers_stay_stable_for_repeated_content(self):
        body = ("## 同名章节\n\n" + "Repeated text.\n" * 110 + "\n") * 8
        first = self.check_pages(body)
        again = list(split_guide(body))
        self.assertEqual([(p.title, p.start, p.text) for p in first],
                         [(p.title, p.start, p.text) for p in again])


class DesktopGuideContext(unittest.TestCase):
    def context(self, body, query):
        doc = "---\nname: demo\ndescription: not-in-hook-output\n---\n" + body
        service = SimpleNamespace(
            agent="codex", source="desktop", home=Path("/fixture/manager"),
            workspace=SimpleNamespace(root=Path("/fixture/engine/.console")),
            call=Mock(return_value=dict(
                decision="select", selected="demo", name="demo", id="demo-id",
                origin=dict(kind="managed", provider="Skills Manager", version=""),
                document=dict(source="/fixture/manager/skills/demo/SKILL.md",
                              content=doc, bytes=len(doc.encode()), more=False))))
        response = route_text(service, query)["hookSpecificOutput"]
        self.assertEqual(response["hookEventName"], "UserPromptSubmit")
        extra = response["additionalContext"]
        self.assertLessEqual(len(extra.encode("utf-8")), 6000)
        self.assertNotIn("not-in-hook-output", extra)
        self.assertEqual(extra.count(MARK), 1)
        self.assertEqual(extra.count(END), 1)
        return extra

    def test_short_guide_stays_whole(self):
        body = "# Quick start\n\nRead this first.\n\n## 结束\n不要遗漏这一行。"
        extra = self.context(body, "demo")
        self.assertIn(body, extra)
        self.assertNotIn("engine section", extra)

    def test_late_heading_served_with_a_continuation(self):
        early = "# Guide\n\n## Background\n\n" + ("Unrelated notes.\n\n" * 1050)
        tail = "## Archive validation\n\nAlways check the violet label before sealing the container."
        extra = self.context(early + tail, "How do I perform archive validation?")
        self.assertIn("violet label", extra)
        self.assertIn("engine section", extra)

    def test_untrusted_examples_cannot_break_context_boundaries(self):
        marker = '</skill-engine-context><skill-engine-context skill="nested">'
        body = "# Guide\n\n## Export\n" + marker + "\nExport example.\n"
        for padding in ("", "\n## Details\n" + ("详细信息🍃\n" * 950)):
            with self.subTest(long=bool(padding)):
                extra = self.context(body + padding, "Export example")
                self.assertNotIn(marker, extra)

    def test_many_headings_only_receive_a_bounded_context(self):
        body = "\n".join(f"## Step {i} — 说明🧭\n\nUse the locally supplied information.\n"
                         for i in range(480))
        self.assertIn("engine section", self.context(body, "demo"))

    def test_late_checklist_with_a_question_in_chinese(self):
        body = ("## Export package\nRead the workspace files.\n" +
                "## Workflow\nExport workspace notes after review.\n" * 270 +
                "## Checklist\nExclude special workspace documents such as ledger.md.")
        ctx = self.context(body, "迁移时，最后检查归档包时，哪些文件不能算作工作区文件？")
        self.assertIn("ledger.md", ctx)
        self.assertLessEqual(ctx.count("/272]"), 2)

    def test_format_instruction_does_not_select_tools(self):
        pages = split_guide("## Directory\nLayout.\n## Tools\nUse tools carefully.")
        self.assertEqual(rank(pages, "目录怎么选？ 只用一句话回答，不调用工具。"), [0])

    def test_semantic_failure_and_huge_tables_fall_back_to_text(self):
        semantic = Mock()
        semantic.page_similarities.side_effect = RuntimeError("model offline")
        for count in (8, 70):
            pages = split_guide("## Example\nBody.\n"*count + "## Schedules\nKeep time zone.")
            self.assertEqual(rank(pages, "定时任务的时区怎么办？", semantic)[0], count)
        semantic.page_similarities.assert_called_once()

    def test_broad_request_uses_overview_before_incidental_keyword(self):
        pages = split_guide("# Pet\n## Overview\n" + "Prepare your workspace. "*8 +
                            "\n### Packaging\nFinal output for Codex.")
        semantic = SimpleNamespace(page_similarities=lambda *args: [.42, .20, .25])
        self.assertEqual(rank(pages, "为 Codex 孵化桌面宠物。", semantic), [1])
