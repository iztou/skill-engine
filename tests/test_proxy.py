"""Loopback transport tests with a gated SSE upstream and dummy credentials."""
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler
import json
import os
from threading import Event, Thread
import unittest
from unittest.mock import patch

from skill_engine.http_api import _Server
from skill_engine.proxy import create_server

LOCAL = "client-test-token"
SECRET = "provider-test-key"
ENV = {"SKILL_ENGINE_PROXY_TOKEN": LOCAL, "SKILL_ENGINE_UPSTREAM_KEY": SECRET}
FIRST = b'data: {"choices":[{"delta":{"tool_calls":[{"index":0}]}}]}\n\n'
END = b"data: [DONE]\n\n"


class Provider(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def handle_request(self):
        payload = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        body = json.loads(payload) if payload else {}
        self.server.calls.append((self.path, self.headers, body))
        if body.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for chunk in (FIRST, END):
                self.wfile.write(b"%x\r\n" % len(chunk) + chunk + b"\r\n")
                self.wfile.flush()
                if chunk == FIRST and not self.server.gate.wait(3):
                    return
            self.wfile.write(b"0\r\n\r\n")
            return
        if body.get("stall"):
            self.server.gate.wait(2)
            return
        status = body.get("status", 200)
        response = b'{"error":"rate limited"}' if status == 429 else b'{"tool_calls":[{"id":"call-1"}]}'
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.send_header("Set-Cookie", "not-for-client")
        self.send_header("X-Request-ID", "provider-id")
        if status == 429:
            self.send_header("Retry-After", "7")
        elif status == 307:
            self.send_header("Location", "/v1/messages")
        self.end_headers()
        self.wfile.write(response)

    do_GET = do_POST = handle_request


def transform(path, body):
    if body.get("fail"):
        raise RuntimeError("local secret " + SECRET)
    return {**body, "context": "Injected for " + path}


class ProxyTests(unittest.TestCase):
    def start(self, server):
        thread = Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        return server

    def setUp(self):
        self.up = self.start(_Server(("127.0.0.1", 0), Provider))
        self.up.calls = []
        self.up.gate = Event()
        self.addCleanup(self.up.gate.set)
        self.origin = f"http://127.0.0.1:{self.up.server_port}/v1/"
        with patch.dict(os.environ, ENV):
            self.proxy = self.start(create_server(transform, self.origin, timeout=4))
        self.assertEqual(self.proxy.server_address[0], "127.0.0.1")

    def request(self, path="/v1/responses", body=None, status=200, headers=None,
                method="POST", auth="Authorization"):
        conn = HTTPConnection("127.0.0.1", self.proxy.server_port, timeout=2)
        self.addCleanup(conn.close)
        options = {"Content-Type": "application/json"}
        if auth:
            options[auth] = ("Bearer " if auth == "Authorization" else "") + LOCAL
        options.update(headers or {})
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        if method == "POST" and body is None:
            body = b"{}"
        conn.request(method, path, body, options)
        response = conn.getresponse()
        self.addCleanup(response.close)
        self.assertEqual(response.status, status)
        return response

    def test_openai_and_tools(self):
        for path in ("/v1/chat/completions", "/v1/responses"):
            body = {"model": "test", "tools": [{"type": "function", "name": "sample"}],
                    "messages": [{"role": "tool", "tool_call_id": "call-1", "content": "结果"}]}
            resp = self.request(path, body, headers={"Cookie": "browser",
                                                    "OpenAI-Beta": "test", "X-Other": LOCAL})
            self.assertEqual(json.load(resp)["tool_calls"][0]["id"], "call-1")
            self.assertEqual(resp.getheader("x-request-id"), "provider-id")
            self.assertIsNone(resp.getheader("Set-Cookie"))
            route, hdr, data = self.up.calls[-1]
            self.assertEqual(route, path)
            self.assertEqual(data, {**body, "context": "Injected for " + path})
            self.assertEqual(hdr["Authorization"], "Bearer " + SECRET)
            self.assertEqual(hdr["OpenAI-Beta"], "test")
            self.assertNotIn(LOCAL, str(hdr))
            self.assertNotIn("Cookie", hdr)

    def test_anthropic(self):
        self.request("/v1/messages?beta=true", auth="x-api-key",
                     headers={"anthropic-version": "demo", "anthropic-beta": "stream"}).read()
        path, hdr, body = self.up.calls[0]
        self.assertEqual(path, "/v1/messages?beta=true")
        self.assertEqual(hdr["x-api-key"], SECRET)
        self.assertEqual(hdr["anthropic-version"], "demo")
        self.assertEqual(hdr["anthropic-beta"], "stream")
        self.assertNotIn("Authorization", hdr)
        self.assertEqual(body["context"], "Injected for /v1/messages")

    def test_models(self):
        self.request("/v1/models", method="GET").read()
        self.assertEqual(self.up.calls[0][0], "/v1/models")
        self.assertEqual(self.up.calls[0][2], {})
        self.request("/v1/models", method="GET", auth="x-api-key").read()
        self.assertEqual(self.up.calls[1][1]["x-api-key"], SECRET)

    def test_incremental_stream(self):
        resp = self.request("/v1/chat/completions", {"stream": True})
        self.assertEqual(resp.getheader("Content-Type"), "text/event-stream")
        # The upstream cannot finish the stream until this client sees the first event.
        self.assertEqual(resp.read(len(FIRST)), FIRST)
        self.up.gate.set()
        self.assertEqual(resp.read(), END)

    def test_no_forwarding(self):
        self.request(auth=None, status=401)
        self.request(headers={"Authorization": "Bearer wrong"}, status=401)
        self.request(headers={"x-api-key": LOCAL}, status=401)
        self.request(headers={"Host": "bad.invalid"}, status=403)
        self.request(headers={"Origin": "null"}, status=403)
        self.request(headers={"Transfer-Encoding": "chunked"}, status=400)
        self.request(headers={"Content-Type": "text/plain"}, status=415)
        self.request(headers={"Content-Length": "999999999"}, status=413)
        self.request(body=b"{", status=400)
        self.request("/v1/responses", method="GET", status=405)
        self.request("/v1/responses?redirect=foo", status=404)
        self.request("/v1/files", status=404)
        resp = self.request(body={"fail": True}, status=500)
        self.assertNotIn(SECRET.encode(), resp.read())
        self.assertFalse(self.up.calls)

    def test_errors(self):
        resp = self.request(body={"status": 429}, status=429)
        self.assertEqual(resp.getheader("Retry-After"), "7")
        self.assertEqual(json.load(resp)["error"], "rate limited")
        redirect = self.request(body={"status": 307}, status=502)
        self.assertIsNone(redirect.getheader("Location"))
        self.assertEqual(len(self.up.calls), 2)
        self.proxy.upstream_timeout = 0.1
        self.request(body={"stall": True}, status=504)
        self.up.gate.set()

    def test_configuration(self):
        with patch.dict(os.environ, ENV):
            for url in ("http://example.invalid", "https://token@bad.invalid",
                        "https://example.invalid/../", "https://example.invalid?k=secret",
                        "ftp://127.0.0.1", ""):
                with self.assertRaises(ValueError):
                    create_server(transform, url)
            with create_server(transform, "https://example.invalid/gateway/v1") as server:
                self.assertEqual(server.origin[-1], "/gateway")
            for token in ("", "bad\nkey", SECRET):
                os.environ["SKILL_ENGINE_PROXY_TOKEN"] = token
                with self.assertRaises(ValueError):
                    create_server(transform, self.origin)
