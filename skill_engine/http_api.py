"""Loopback JSON API. Agent identity and policy belong to the process."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import os
from socketserver import TCPServer
import sys
import threading


MAX_BODY = 64 * 1024
ROUTES = {
    "/health": ("GET", None),
    "/v1/doctor": ("GET", "doctor"),
    "/v1/search": ("POST", "search"),
    "/v1/route": ("POST", "route"),
    "/v1/section": ("POST", "section"),
    "/v1/load": ("POST", "load"),
}


class _Handler(BaseHTTPRequestHandler):
    timeout = 5
    server_version = "SkillEngine"
    sys_version = ""

    def log_message(self, *_):
        # Request paths and values may contain sensitive data.
        pass

    def _reply(self, status, data, **headers):
        body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.send_header("Content-Length", str(len(body)))
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _fail(self, status, code, **headers):
        self._reply(status, {"schema": self.server.schema, "error": code}, **headers)

    def send_error(self, code, message=None, explain=None):
        # Never reflect the request line in errors from the HTTP parser.
        self._fail(code, "http_error")

    def _authorized(self):
        hosts = self.headers.get_all("Host", [])
        if (len(hosts) != 1 or hosts[0].lower() not in self.server.allowed_hosts
                or "Origin" in self.headers or "Sec-Fetch-Site" in self.headers):
            self._fail(403, "local_clients_only")
            return False
        if self.server.bearer:
            auth = self.headers.get_all("Authorization", [])
            if len(auth) != 1 or not hmac.compare_digest(auth[0].encode(), self.server.bearer):
                self._fail(401, "unauthorized", **{"WWW-Authenticate": "Bearer"})
                return False
        return True

    def _body(self):
        types = self.headers.get_all("Content-Type", [])
        if (len(types) != 1 or self.headers.get_content_type() != "application/json"
                or "Content-Encoding" in self.headers):
            self._fail(415, "expected_json")
            return None
        lengths = self.headers.get_all("Content-Length", [])
        if not lengths:
            self._fail(411, "length_required")
            return None
        if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit():
            self._fail(400, "invalid_length")
            return None
        if len(lengths[0]) > 10 or int(lengths[0]) > MAX_BODY:
            self._fail(413, "payload_too_large")
            return None
        size = int(lengths[0])
        try:
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError
            params = json.loads(body.decode("utf-8"))
            if not isinstance(params, dict):
                raise ValueError
        except TimeoutError:
            self._fail(408, "request_timeout")
            return None
        except (ValueError, RecursionError):
            self._fail(400, "invalid_json_object")
            return None
        return params

    def _dispatch(self):
        if not self._authorized():
            return
        if "Transfer-Encoding" in self.headers:
            return self._fail(400, "unsupported_encoding")
        if self.path not in self.server.routes:
            return self._fail(404, "not_found")
        method, action = self.server.routes[self.path]
        if self.command != method:
            return self._fail(405, "method_not_allowed", Allow=method)
        if action is None:
            return self._reply(200, {"schema": self.server.schema, "status": "ok"})
        params = self._body() if method == "POST" else {}
        if params is None:
            return
        try:
            # The local model and caches are shared across connections.
            with self.server.call_lock:
                data = self.server.service.call(action, params)
        except PermissionError:
            return self._fail(403, "read_blocked")
        except FileNotFoundError:
            return self._fail(404, "not_found")
        except ValueError:
            return self._fail(400, "invalid_request")
        except Exception:
            return self._fail(500, "service_error")
        self._reply(200, data)

    do_GET = do_POST = _dispatch


class _Server(ThreadingHTTPServer):
    schema = 1

    def server_bind(self):
        # No reverse DNS at startup. This server always uses numeric loopback.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address

    def handle_error(self, request, client_address):
        # A closed client socket must not cause tracebacks with local paths.
        if not isinstance(sys.exception(), OSError):
            print("Skill Engine HTTP request failed", file=sys.stderr)


def create_server(service, port=0, *, gateway=None):
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("port must be an integer from 0 to 65535")
    token = os.environ.get("SKILL_ENGINE_TOKEN")
    if token is not None and (not token.isascii() or not token.isprintable()
                              or not token or " " in token):
        raise ValueError("SKILL_ENGINE_TOKEN must contain printable non-space ASCII")
    routes = ROUTES
    if gateway is not None:
        actions = ("choose", "decline") if gateway.chooser_only else ("probe", "offer", "choose", "decline")
        routes = {"/health": ROUTES["/health"], **{"/v2/" + a: ("POST", a) for a in actions}}
    server = _Server(("127.0.0.1", port), _Handler)
    server.schema = 2 if gateway is not None else 1
    server.routes = routes
    server.service = gateway if gateway is not None else service
    server.call_lock = threading.Lock()
    server.bearer = ("Bearer " + token).encode() if token else None
    server.allowed_hosts = {f"{name}:{server.server_port}" for name in ("127.0.0.1", "localhost")}
    if server.server_port == 80:
        server.allowed_hosts.update(("127.0.0.1", "localhost"))
    return server


def serve(service, port=0, *, gateway=None):
    with create_server(service, port, gateway=gateway) as server:
        auth = "Bearer" if server.bearer else "no authentication"
        print(f"Skill Engine HTTP http://127.0.0.1:{server.server_port} ({auth})",
              file=sys.stderr, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
