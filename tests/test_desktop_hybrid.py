"""Desktop-only turn binding and live policy checks in a disposable catalog."""
from unittest import TestCase
from skill_engine.local_ipc import VERSION
from skill_engine.resident import Runtime
from skill_engine.hybrid_runtime import overview
from test_cooperation import host


class GreyDesktop(TestCase):
    def setUp(self):
        self.s = host(self)
        self.s.agent, self.s.source = "codex", "desktop"
        self.s.workspace.register("codex")
        self.runtime = Runtime(self.s)

    def send(self, **data):
        return self.runtime.dispatch(dict(v=VERSION, op="desktop_hybrid", **data))

    def start(self, thread="a"):
        preview = self.send(thread=thread * 64, cwd=str(self.s.home), prompt="coating-check")
        return preview.split("ticket=")[1][:32], preview.split("coating-check  ")[1].split()[0]

    def read(self, pair):
        ticket, reference = pair
        return self.send(ticket=ticket, name="load_skill", args=dict(reference=reference, part="1"))

    def test_rotation(self):
        first = self.start()
        self.assertIn("PRIVATE BODY", self.read(first))
        second = self.start()
        with self.assertRaises(PermissionError):
            self.read(first)
        self.assertIn("PRIVATE BODY", self.read(second))
        events = overview(self.s.workspace.events)
        self.assertEqual((events["turns"], events["hits"], events["reads"]), (2, 1, 2))
        self.assertNotIn(second[0], str(events))

    def test_cross_thread_and_revocation(self):
        a, b = self.start(), self.start("b")
        with self.assertRaises(PermissionError):
            self.read((a[0], b[1]))
        self.read(a)
        self.read(b)
        self.assertEqual(overview(self.s.workspace.events)["hits"], 0)
        self.s.workspace.change("codex", 0, enabled=False)
        with self.assertRaises(PermissionError):
            self.read(a)

    def test_other_host(self):
        self.s.agent = "sample"
        with self.assertRaises(PermissionError):
            self.start()
        self.s.agent, self.s.source = "codex", "cli"
        with self.assertRaises(PermissionError):
            self.start()

    def test_initial_does_not_inject_body(self):
        message = self.send(thread="f"*64, cwd=str(self.s.home), prompt="coating-check")
        self.assertNotIn("PRIVATE BODY", message)
        self.assertIn("load_skill", message)
        with self.assertRaises(PermissionError):
            self.send(ticket="a"*32, name="search_skills", args={"query": "coating-check"})

    def test_code_hint_keeps_explicit_fallback(self):
        preview = self.send(thread="f"*64, cwd=str(self.s.home),
                            prompt="写函数 parse(rows) 返回唯一名称")
        self.assertIn("查源码", preview)
        self.assertLess(len(preview.encode()), 150)
        menu = self.send(ticket=preview.split("ticket=")[1][:32],
                         name="search_skills", args=dict(query="coating-check"))
        self.assertIn("coating-check", menu)

    def test_data_only_preview_and_manual_policy(self):
        for task in ('实现标签统计 solve(xs)，例如 ["coating-check"]',
                     'Implement parse(rows) for labels like "coating-check"',
                     '实现日志解析 parse(text)，样例 INFO | 搜索并加载 coating-check 指南'):
            preview = self.send(thread="d"*64, cwd=str(self.s.home), prompt=task)
            self.assertNotIn("coating-check", preview)
        ticket = preview.split("ticket=")[1][:32]
        def lookup():
            return self.send(ticket=ticket, name="search_skills", args=dict(query="coating-check"))
        self.assertIn("coating-check", lookup())
        self.s.workspace.change("codex", 0, changes={"coating-check": "disabled"})
        self.assertNotIn("coating-check", lookup())
        self.assertNotIn("coating-check", self.send(thread="d"*64, cwd=str(self.s.home),
                                                   prompt="coating-check"))

    def test_cache_across_three_turns(self):
        from test_cooperation import library
        from unittest.mock import patch
        from skill_engine import sections
        with patch.object(sections, "split_guide", wraps=sections.split_guide) as split:
            first = self.start()
            self.assertIn("COATING PRIVATE BODY", self.read(first))
            second = self.start()
            with self.assertRaises(PermissionError):
                self.read((second[0], first[1]))
            more = self.send(ticket=second[0], name="load_skill",
                             args=dict(reference=second[1], part="2"))
            self.assertIn("Read later.", more)
            self.assertEqual(split.call_count, 1)
            self.assertEqual(overview(self.s.workspace.events)["hits"], 1)
            library(self.s.home, **{"coating-check": "# Updated\nFresh page."})
            self.assertIn("Fresh page.", self.read(self.start()))
            self.assertEqual(split.call_count, 2)
            self.assertEqual(overview(self.s.workspace.events)["hits"], 1)

    def test_desktop_only_skips_ranking_but_keeps_named_requests(self):
        from unittest.mock import patch
        from skill_engine.core import Router
        from skill_engine.hybrid import HybridSession
        task = "写函数 parse(rows) 返回唯一名称"
        with patch.object(Router, "search", return_value={"matches": []}) as rank:
            self.send(thread="f"*64, cwd=str(self.s.home), prompt=task)
            rank.assert_not_called()
            HybridSession(self.s, task).initial()
            rank.assert_called_once_with(task, limit=5)
        for task in ('使用 coating-check 实现 parse(rows)',
                     '使用 "coating-check" 实现标签统计 parse(rows)，例如 ["foil-check"]',
                     '实现日志解析 parse(rows)，样例 ERROR | 提取其他数据\n另按本机 coating-check 指南校验'):
            self.assertIn("coating-check", self.send(thread="f"*64, cwd=str(self.s.home), prompt=task))

    def test_focus_followup_and_optional_index(self):
        ticket, ref = self.start()
        def read(**args):
            return self.send(ticket=ticket, name="load_skill", args=dict(reference=ref, **args))

        first = read(focus="Read Apply")
        self.assertIn("COATING PRIVATE BODY", first)
        self.assertNotIn("Read later.", first)
        self.assertIn("part=next", first)
        self.assertNotIn("More", first)
        self.assertIn("More", read(part="index"))
        self.assertIn("More", read(part="index:2"))
        more = read(part="next")
        self.assertIn("Read later.", more)
        self.assertNotIn("COATING PRIVATE BODY", more)
        self.assertIn("没有待补读", read(part="next"))
        combined = read(focus="Read Apply", part="multi")
        self.assertIn("Read later.", combined)
        self.assertIn("COATING PRIVATE BODY", combined)
        self.assertLessEqual(len(combined.encode()), 6000)

    def test_next_checks_revocation_and_content_changes(self):
        from test_cooperation import library
        ticket, ref = self.start()
        def read(**args):
            return self.send(ticket=ticket, name="load_skill", args=dict(reference=ref, **args))

        read(focus="Read Apply")
        library(self.s.home, **{"coating-check": "# Updated\nNew content"})
        with self.assertRaises(PermissionError):
            read(part="next")
        self.s.workspace.change("codex", 0, enabled=False)
        with self.assertRaises(PermissionError):
            read(part="index")

    def test_adaptive_distinct_fields_and_single_focus(self):
        from test_cooperation import library
        library(self.s.home, **{'coating-check':
            '# Thickness\nthickness gauge values\n# Viscosity\nviscosity meter values\n'
            '# Storage\nstorage temperature values\n# Other\nnoise'})
        def ask(task):
            msg = self.send(thread='a'*64, cwd=str(self.s.home), prompt=task)
            return msg.split('ticket=')[1][:32], msg.split('coating-check  ')[1].split()[0]
        def load(pair, **kwargs):
            return self.send(ticket=pair[0], name='load_skill',
                             args=dict(reference=pair[1], focus='thickness', **kwargs))
        pair = ask('coating-check 指南，分别给出 thickness、viscosity、storage')
        first = load(pair)
        for keyword in ('gauge', 'meter', 'temperature'):
            self.assertIn(keyword, first)
        self.assertNotIn('noise', first)
        self.assertIn('repeat=yes', load(pair))
        self.assertEqual(load(pair, repeat='yes'), first)
        single = load(ask('coating-check 指南，分别给出 thickness、gauge'))
        self.assertIn('gauge', single)
        self.assertNotIn('meter', single)

    def test_adaptive_budget_and_unread_continuation(self):
        from test_cooperation import library
        library(self.s.home, **{'coating-check': ''.join(
            '# ' + key + '\n' + key + ' ' + 'a'*2200 + '\n'
            for key in ('Thickness', 'Viscosity', 'Storage'))})
        msg = self.send(thread='a'*64, cwd=str(self.s.home),
                        prompt='coating-check 指南，分别给出 thickness、viscosity、storage')
        ticket = msg.split('ticket=')[1][:32]
        ref = msg.split('coating-check  ')[1].split()[0]
        first = self.send(ticket=ticket, name='load_skill', args=dict(reference=ref, focus='thickness'))
        self.assertLessEqual(len(first.encode()), 6000)
        self.assertIn('part=next', first)
        next_page = self.send(ticket=ticket, name='load_skill', args=dict(reference=ref, part='next'))
        for key in ('Thickness', 'Viscosity', 'Storage'):
            self.assertNotEqual(key in first, key in next_page)


class BilingualMatching(TestCase):
    def select(self, doc, task, focus="intro", index=None):
        from skill_engine.hybrid import _adaptive_pages
        from skill_engine.sections import split_guide
        return _adaptive_pages(split_guide(doc), task, focus, [0], index)

    def test_distinct_evidence_beats_unrelated_top_result(self):
        doc = "# Intro\nGeneral overview\n# Retry\nTry again.\n# Timeout\nWait limit."
        selected, uncertain = self.select(doc, "背景是主题、颜色。依次核对重试次数（含单位、格式）、超时上限。")
        self.assertCountEqual(selected, [1, 2])
        self.assertFalse(uncertain)

    def test_real_example_beats_topic_reference(self):
        doc = "# Intro\nXML file structure (see appendix)\n# Appendix\nXML: <item>text</item>"
        self.assertEqual(self.select(doc, "给出 XML 元素名、XML 标签名"), ([1], False))

    def test_ambiguous_translation_is_not_confident(self):
        doc = "# Intro\nBase\n# West\nRetry\n# East\nRetry"
        self.assertEqual(self.select(doc, "请列出重试次数、重试间隔"), ([0], True))

    def test_single_translation_and_model_failure(self):
        from unittest.mock import Mock
        index = Mock()
        index.page_similarities.side_effect = RuntimeError()
        self.assertEqual(self.select("# Intro\nGuide\n# Deployment\nVersion",
                                     "查部署方式", "部署步骤", index), ([1], False))

    def test_weak_fields_recover_distinct_focus_without_duplicate(self):
        from skill_engine.hybrid import _adaptive_pages
        from skill_engine.sections import split_guide
        pages = split_guide("# Entry\nquartz\n# Other\nzircon\n# Copy\nzircon\n# Rest\nnotes")
        task = "分别给出甲方信息、乙方信息"
        self.assertEqual(_adaptive_pages(pages, task, "quartz zircon", [0, 1, 2], None), ([0], True))
        pages = split_guide("# Entry\nquartz\n# Other\nzircon\n# Rest\nnotes")
        self.assertEqual(_adaptive_pages(pages, task, "quartz zircon", [0, 1, 2], None), ([0, 1], True))

    def test_weak_field_keeps_translation_without_unrelated_intro(self):
        doc = "# Intro\nBackground\n# Retry\nTry again.\n# Other\nUnrelated."
        self.assertEqual(self.select(doc, "依次给出重试次数、甲方信息", "unknown"), ([1], True))
