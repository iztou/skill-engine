"""Loopback-only, fixed-origin gateway for JSON model calls and streamed results."""
import hmac
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from ipaddress import ip_address
import json
import math
import os
import re
import sys
from urllib.parse import urlsplit

from .http_api import _Handler, _Server

MAX_REQUEST = 16 * 1024 * 1024
ROUTES = {
    "/v1/models": "GET",
    "/v1/chat/completions": "POST",
    "/v1/responses": "POST",
    "/v1/messages": "POST",
    "/v1/messages?beta=true": "POST",
}
RETURN_HEADERS = {"content-type", "content-encoding", "retry-after", "retry-after-ms",
                  "x-request-id", "request-id", "openai-processing-ms"}


def _origin(url):
    try:
        parts = urlsplit(url)
        port, host = parts.port, parts.hostname
    except ValueError:
        raise ValueError("invalid upstream URL") from None
    if (parts.scheme not in ("https", "http") or not host or parts.username is not None
            or "?" in url or "#" in url or port == 0 or not url.isascii()
            or not url.isprintable() or " " in url or "\\" in url
            or not re.fullmatch(r"(?:/[a-zA-Z0-9_.~-]+)*/?", parts.path)
            or any(segment in {".", ".."} for segment in parts.path.split("/"))):
        raise ValueError("expected an upstream base URL without credentials or query parameters")
    if parts.scheme == "http":
        if host.lower() == "localhost":
            host = "127.0.0.1"
        if not ip_address(host).is_loopback:
            raise ValueError("plaintext upstream must use a loopback address")
    return (HTTPSConnection if parts.scheme == "https" else HTTPConnection,
            host, port, parts.path.rstrip("/").removesuffix("/v1"))


class _Proxy(_Handler):
    # Inherit the JSON error writer and disabled request logging from the local API.
    protocol_version = "HTTP/1.1"

    def _authorize(self):
        if not super()._authorized():
            return False
        bearer = self.headers.get_all("Authorization", [])
        keys = self.headers.get_all("x-api-key", [])
        if len(bearer) + len(keys) == 1:
            expected = (b"Bearer " if bearer else b"") + self.server.local_token
            if hmac.compare_digest((bearer or keys)[0].encode(), expected):
                return True
        self._fail(401, "unauthorized", **{"WWW-Authenticate": "Bearer"})
        return False

    def _payload(self, path):
        if (len(self.headers.get_all("Content-Type", [])) != 1
                or self.headers.get_content_type() != "application/json"
                or "Content-Encoding" in self.headers):
            return self._fail(415, "expected_json")
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not re.fullmatch("[0-9]+", lengths[0]):
            return self._fail(400, "invalid_length")
        if len(lengths[0]) > 10 or int(lengths[0]) > MAX_REQUEST:
            return self._fail(413, "payload_too_large")
        try:
            data = self.rfile.read(int(lengths[0]))
            if len(data) != int(lengths[0]):
                raise ValueError
            obj = json.loads(data.decode("utf-8"))
            if not isinstance(obj, dict):
                raise ValueError
            transformed = self.server.transform(path, obj)
            if not isinstance(transformed, dict):
                raise TypeError
            return json.dumps(transformed, ensure_ascii=False, allow_nan=False).encode()
        except TimeoutError:
            return self._fail(408, "request_timeout")
        except (ValueError, RecursionError):
            return self._fail(400, "invalid_request")
        except PermissionError:
            return self._fail(403, "blocked")
        except Exception:
            return self._fail(500, "transform_error")

    def _upstream_headers(self, path):
        headers = {"Accept-Encoding": "identity"}
        if self.command == "POST":
            headers["Content-Type"] = "application/json"
        if path == "/v1/messages" or (path == "/v1/models" and "x-api-key" in self.headers):
            headers["x-api-key"] = self.server.key
            headers["anthropic-version"] = "2023-06-01"
        else:
            headers["Authorization"] = "Bearer " + self.server.key
        for name in ("accept", "anthropic-version", "anthropic-beta", "openai-beta",
                     "idempotency-key", "x-client-request-id"):
            value = self.headers.get(name)
            if value and value.isascii() and value.isprintable() and self.server.local_token not in value.encode():
                headers[name] = value
        return headers

    def _relay(self, response):
        if response.status < 200 or 300 <= response.status < 400:
            return self._fail(502, "unexpected_upstream_response")
        self.send_response(response.status)
        for name, value in response.getheaders():
            key = name.lower()
            if (key in RETURN_HEADERS or key.startswith(("x-ratelimit-", "anthropic-ratelimit-"))):
                if value.isprintable() and self.server.key not in value:
                    self.send_header(name, value)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.close_connection = True
        chunked = self.request_version == "HTTP/1.1" and response.status != 204
        if chunked:
            self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        # read1 returns available bytes even if an SSE event is much smaller than
        # the buffer. No event parsing or reserialization, including tool deltas.
        while block := response.read1(65536):
            if chunked:
                self.wfile.write(b"%x\r\n" % len(block) + block + b"\r\n")
            else:
                self.wfile.write(block)
            self.wfile.flush()
        if chunked and not response.length:
            self.wfile.write(b"0\r\n\r\n")

    def _dispatch(self):
        if not self._authorize():
            return
        if "Transfer-Encoding" in self.headers:
            return self._fail(400, "unsupported_encoding")
        if self.path not in ROUTES:
            return self._fail(404, "not_found")
        if ROUTES[self.path] != self.command:
            return self._fail(405, "method_not_allowed", Allow=ROUTES[self.path])
        path = self.path.partition("?")[0]
        body = None
        if self.command == "POST":
            body = self._payload(path)
            if body is None:
                return
        connection, host, port, prefix = self.server.origin
        upstream = connection(host, port, timeout=self.server.upstream_timeout)
        try:
            try:
                upstream.request(self.command, prefix + self.path, body, self._upstream_headers(path))
                response = upstream.getresponse()
            except TimeoutError:
                return self._fail(504, "upstream_timeout")
            except (OSError, HTTPException):
                return self._fail(502, "upstream_unavailable")
            with response:
                try:
                    self._relay(response)
                except (OSError, HTTPException):
                    # Never inject a second HTTP response into a partial model stream.
                    self.close_connection = True
        finally:
            upstream.close()

    do_GET = do_POST = _dispatch


def create_server(transform, upstream, port=0, timeout=60):
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("port must be an integer from 0 to 65535")
    if type(timeout) not in (float, int) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be positive and finite")
    origin = _origin(upstream)
    token = os.environ.get("SKILL_ENGINE_PROXY_TOKEN", "")
    key = os.environ.get("SKILL_ENGINE_UPSTREAM_KEY", "")
    if token == key or not all(re.fullmatch(r"[!-~]+", v) for v in (token, key)):
        raise ValueError("set distinct non-empty SKILL_ENGINE_PROXY_TOKEN and SKILL_ENGINE_UPSTREAM_KEY")
    server = _Server(("127.0.0.1", port), _Proxy)
    server.origin = origin
    server.upstream_timeout = timeout
    server.transform = transform
    server.local_token = token.encode()
    server.key = key
    server.bearer = None  # _authorize checks two client conventions instead.
    server.allowed_hosts = {f"{name}:{server.server_port}" for name in ("127.0.0.1", "localhost")}
    if server.server_port == 80:
        server.allowed_hosts.update(("127.0.0.1", "localhost"))
    return server


def serve(transform, upstream, port=0, timeout=60):
    with create_server(transform, upstream, port, timeout) as server:
        print(f"Skill Engine proxy http://127.0.0.1:{server.server_port}", file=sys.stderr, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
