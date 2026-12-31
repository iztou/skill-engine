"""Private workspace and socket only. Never contact an installed desktop."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase

from skill_engine.hybrid import Guide, PageCache
from skill_engine.hybrid_runtime import ResidentHybrid, overview
from skill_engine.resident import Runtime, bound_server
from test_cooperation import host, library


class ResidentTests(TestCase):
    def setUp(self):
        self.service = host(self)
        self.events = self.service.workspace.events
        self.socket = Path(self.enterContext(TemporaryDirectory(dir="/tmp"))) / "test.sock"
        self.runtime = Runtime(self.service)
        self.server = self.enterContext(bound_server(self.socket, self.runtime))
        thread = Thread(target=self.server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.server.shutdown)
        self.client = self.enterContext(ResidentHybrid(self.socket, self.service.home))
        self.task = "coating-check"
        self.ref = self.start(self.client)

    def start(self, client):
        menu = client.initial(self.task)
        self.assertIn("coating-check", menu)
        return menu.split("coating-check  ")[1].split()[0]

    def load(self, ref, **kwargs):
        return self.client.dispatch("load_skill", dict(reference=ref, **kwargs))

    def test_turn_reuse_isolation_and_duplicate(self):
        original = self.load(self.ref, part="1")
        self.assertIn("PRIVATE BODY", original)
        self.assertEqual(self.client.last["cached"], 0)
        notice = self.load(self.ref, part="1")
        self.assertNotIn("PRIVATE BODY", notice)
        self.assertEqual(self.client.last["saved"], len(original.encode()) - len(notice.encode()))
        self.assertEqual(self.load(self.ref, part="1", repeat="yes"), original)
        with ResidentHybrid(self.socket, self.service.home) as other:
            ref = self.start(other)
            with self.assertRaises(ValueError):
                other.dispatch("load_skill", dict(reference=self.ref))
            other.dispatch("load_skill", dict(reference=ref))
            self.assertFalse(other.last["cached"])
        new = self.start(self.client)
        self.assertNotEqual(new, self.ref)
        with self.assertRaises(ValueError):
            self.load(self.ref)
        self.assertIn("PRIVATE BODY", self.load(new, part="1"))
        self.assertEqual(self.client.last["cached"], 1)
        stats = overview(self.events, agent="sample")
        self.assertEqual((stats["turns"], stats["reads"], stats["errors"], stats["hits"]), (3,5,2,3))
        self.assertGreater(stats["saved"], 0)
        self.assertEqual(overview(self.events, agent="codex")["total"], 0)
        self.assertEqual(len(overview(self.events, limit=2, offset=2)["items"]), 2)

    def test_privacy(self):
        self.client.dispatch("search_skills", {"query":"coating-check PRIVATE_QUERY"})
        self.load(self.ref, focus="PRIVATE_FOCUS")
        with closing(self.events._connect()) as db:
            dump = str([tuple(x) for x in db.execute("select * from hybrid_events")])
        for part in ("PRIVATE_QUERY", "PRIVATE_FOCUS", "PRIVATE BODY", self.ref,
                     self.client.session, self.client.turn):
            self.assertNotIn(part, dump)

    def test_disable_and_refresh(self):
        self.load(self.ref)
        library(self.service.home, **{self.task:"new content"})
        with self.assertRaises(ValueError):
            self.load(self.ref)
        self.assertIn("new content", self.load(self.start(self.client)))
        self.assertEqual(self.client.last["cached"], 0)
        self.service.workspace.change("sample", 0, changes={self.task: "disabled"})
        with self.assertRaises(ValueError):
            self.load(self.client.initial(self.task) or self.ref)
        self.assertNotIn(self.task, self.client.dispatch("search_skills", dict(query=self.task)))

    def test_revoke_cached(self):
        self.load(self.ref)
        self.service.workspace.change("sample", 0, enabled=False)
        with self.assertRaises(ValueError):
            self.load(self.ref)

    def test_expired(self):
        pool = self.runtime.hybrid_sessions
        pool.sessions[self.client.session].touched -= 901
        with self.assertRaises(ValueError):
            self.load(self.ref)
        self.assertFalse(pool.sessions)
        self.client.session = None

    def test_closing(self):
        self.client.close()
        self.assertFalse(self.runtime.hybrid_sessions.sessions)

    def test_only_preview_suppressed(self):
        self.assertFalse(self.client.initial("只给译文 coating-check"))
        self.assertIn(self.task, self.client.dispatch("search_skills", dict(query=self.task)))

    def test_cache_limit(self):
        cache = PageCache()
        for i in range(30):
            cache.pages(Guide(str(i), str(i), (), ""), i, [dict(content="A"*100000)])
        self.assertLessEqual(len(cache.entries), 12)
        self.assertLessEqual(cache.size, 1024*1024)
