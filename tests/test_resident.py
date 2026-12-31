"""Exercises actual private sockets with a fake model backend."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import Mock

from skill_engine.local_ipc import Offline, VERSION, encode, receive, request
from skill_engine.resident import Runtime, bound_server


class LocalModel(unittest.TestCase):
    def setUp(self):
        cache = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(cache.cleanup)
        self.path = Path(cache.name) / "ipc.sock"
        self.service = Mock()
        self.service.call.return_value = dict(decision="select", selected="demo",
                                              document={"content":"private guide"})
        self.runtime = Runtime(self.service)

    @contextmanager
    def listening(self):
        with bound_server(self.path, self.runtime) as server:
            loop = threading.Thread(target=server.serve_forever, args=(.025,), daemon=True)
            loop.start()
            try:
                yield
            finally:
                server.shutdown()
                loop.join()

    def test_concurrent_reuse(self):
        with self.listening():
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(request(self.path)["requests"], 0)
            with ThreadPoolExecutor(max_workers=4) as pool:
                outputs = list(pool.map(lambda _:request(self.path, "test"), range(12)))
            self.assertTrue(all("private guide" in text for text in outputs))
            self.service.call.return_value = {"decision": "blocked"}
            self.assertIsNone(request(self.path,"test"))
            status = request(self.path)
            self.assertEqual((status["requests"],status["injected"],status["errors"]), (13,12,0))
            self.assertEqual(self.service.call.call_count, 13)
            self.assertEqual(status["pid"],os.getpid())

    def test_single_owner_and_cleanup(self):
        with self.listening():
            with self.assertRaises(BlockingIOError), bound_server(self.path,self.runtime):
                self.fail("duplicate server bound")
            self.assertEqual(request(self.path)["requests"],0)
        self.assertFalse(self.path.exists())
        with self.assertRaises(Offline):
            request(self.path,"not submitted")

    def test_refuse_unsafe_paths(self):
        self.path.write_text("keep")
        with self.assertRaises(PermissionError), bound_server(self.path,self.runtime):
            self.fail("regular file replaced")
        self.assertEqual(self.path.read_text(),"keep")
        self.path.parent.chmod(0o755)
        with self.assertRaises(PermissionError), bound_server(self.path,self.runtime):
            self.fail("public directory")

    def test_invalid_requests_and_recovery(self):
        with self.listening():
            for message in ({"op":"route","prompt":"hello","v":VERSION,"agent":"pi"},
                            {"op":"load","v":VERSION}, {"op":"route","prompt":"a"*8200,"v":VERSION}):
                with socket.socket(socket.AF_UNIX) as conn:
                    conn.connect(str(self.path))
                    conn.sendall(encode(message))
                    self.assertFalse(receive(conn,1)["ok"])
            self.assertFalse(self.service.call.called)
            self.service.call.side_effect=RuntimeError("private")
            with self.assertRaisesRegex(ValueError,"could not process"):
                request(self.path,"test")
            self.assertEqual(request(self.path)["errors"],1)
            self.service.call.side_effect=None
            self.assertIn("private guide",request(self.path,"test"))

    def test_timeout_is_not_an_offline_retry(self):
        gate=threading.Event()
        def slow(*args):
            gate.wait(2)
            return {"decision":"none"}
        self.service.call.side_effect=slow
        with self.listening():
            try:
                with self.assertRaises(TimeoutError):
                    request(self.path,"test",timeout=.08)
                self.assertEqual(self.service.call.call_count,1)
            finally:
                gate.set()


class LongHome(unittest.TestCase):
    def test_socket_uses_a_short_private_name_for_long_or_unicode_homes(self):
        from unittest.mock import patch
        from skill_engine.local_ipc import endpoint
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            project=Path(tmp)/'project'
            project.mkdir()
            home=Path(tmp)/('家庭目录'*12)
            with patch.dict(os.environ,{"HOME":str(home)}):
                path=endpoint(project)
                self.assertLess(len(os.fsencode(path)),104)
                self.assertNotEqual(endpoint(project/'sibling'),path)
            with patch.dict(os.environ,{"HOME":str(home)+'2'}):
                self.assertNotEqual(endpoint(project),path)
            with patch.dict(os.environ,{"HOME":tmp}):
                self.assertEqual(endpoint(project).parent,Path(tmp)/'Library/Application Support/SkillEngine')
