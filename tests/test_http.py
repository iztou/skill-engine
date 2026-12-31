from http.client import HTTPConnection
import json
import os
from threading import Thread
import unittest
from unittest.mock import patch

from skill_engine.http_api import MAX_BODY, create_server


class Stub:
    def call(self, action, params):
        if "agent" in params:
            raise ValueError("identity is fixed")
        if params.get("name") == "hidden":
            raise PermissionError("secret disabled")
        if params.get("name") == "missing":
            raise FileNotFoundError("private path")
        if params.get("name") == "broken":
            raise RuntimeError("secret database location")
        return {"schema": 1, "agent": "demo", "action": action, "params": params}


class HttpTests(unittest.TestCase):
    def start_server(self, token=None):
        with patch.dict(os.environ):
            if token is None:
                os.environ.pop("SKILL_ENGINE_TOKEN", None)
            else:
                os.environ["SKILL_ENGINE_TOKEN"] = token
            server = create_server(Stub())
        self.assertEqual(server.server_address[0], "127.0.0.1")
        thread = Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 1)
        self.addCleanup(server.shutdown)
        self.port = server.server_port

    def request(self, path, status, data=None, headers=None, method=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=2)
        try:
            options = {"Content-Type": "application/json", **(headers or {})}
            body = json.dumps(data, ensure_ascii=False).encode() if isinstance(data, dict) else data
            conn.request(method or ("GET" if data is None else "POST"), path, body, options)
            response = conn.getresponse()
            result = response.read()
            self.assertEqual(response.status, status, result)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            return json.loads(result)
        finally:
            conn.close()

    def test_endpoints(self):
        self.start_server()
        self.assertEqual(self.request("/health", 200)["status"], "ok")
        self.assertEqual(self.request("/v1/doctor", 200)["action"], "doctor")
        for action, params in (("search", {"query": "工作树", "limit": 2}),
                               ("route", {"query": "模型排名", "read": True}),
                               ("load", {"name": "modeldial", "lines": "1:2"})):
            result = self.request("/v1/" + action, 200, params)
            self.assertEqual(result["action"], action)
            self.assertEqual(result["params"], params)

    def test_local_requests_only(self):
        self.start_server()
        self.request("/health", 403, headers={"Host": "untrusted.example"})
        self.request("/health", 403, headers={"Origin": "null"})
        self.request("/health", 403, headers={"Sec-Fetch-Site": "cross-site"})
        self.request("/health", 200, headers={"Host": f"localhost:{self.port}"})

    def test_auth(self):
        self.start_server("sample-token")
        self.request("/health", 401)
        self.request("/v1/doctor", 401, headers={"Authorization": "Bearer wrong"})
        self.request("/v1/doctor", 200, headers={"Authorization": "Bearer sample-token"})

    def test_invalid_token(self):
        for token in ("", "with space", "非ASCII"):
            with self.assertRaises(ValueError):
                self.start_server(token)

    def test_bad_requests(self):
        self.start_server()
        self.request("/v1/search?query=private", 404)
        self.request("/v1/route", 405)
        self.request("/health", 405, {})
        self.request("/v1/route", 415, {}, {"Content-Type": "text/plain"})
        self.request("/v1/search", 400, {}, {"Transfer-Encoding": "chunked"})
        self.request("/v1/route", 413, b"x" * (MAX_BODY + 1))
        for body in (b"[]", b"null", b"oops", b"\xff", b"[" * 2000):
            self.request("/v1/route", 400, body)
        self.request("/v1/route", 400, {"agent": "different"})
        self.request("/health", 200)

    def test_service_errors_hidden(self):
        self.start_server()
        for name, status in (("hidden", 403), ("missing", 404), ("broken", 500)):
            result = self.request("/v1/load", status, {"name": name})
            self.assertNotIn("secret", result["error"])
            self.assertNotIn("private", result["error"])
