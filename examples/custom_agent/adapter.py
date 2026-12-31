"""Copy this file into a Python 3.11+ host. No Skill Engine imports or model calls."""

import argparse
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from http.client import HTTPConnection, HTTPException
from importlib.machinery import PathFinder
import json
import os
import re
import shutil
import sys


def _size(value):
    try:
        return len(value.encode()) if isinstance(value, str) else 0
    except UnicodeEncodeError:
        return 0


def detect_capabilities():
    """Inspect a fixed set of tools in this host. Never execute a discovered program."""
    executables = ("agent-browser", "browser-use", "wecom-cli", "tmeet", "libreoffice", "pandoc", "node")
    found = {name for name in executables if shutil.which(name)}
    found.update(name for name in ("openpyxl", "docx", "pptx") if PathFinder.find_spec(name))
    return tuple(sorted(found))


@dataclass(frozen=True)
class Guide:
    context: str = field(default="", repr=False)
    count: int = 0
    read_part: Callable[[str], str] | None = None


@dataclass(frozen=True)
class Agent:
    port: int
    agent: str
    capabilities: tuple[str, ...] = field(default_factory=detect_capabilities)
    timeout: float = 2.0
    token: str = field(default_factory=lambda: os.getenv("SKILL_ENGINE_TOKEN", ""), repr=False)

    def __post_init__(self):
        if not 1 <= self.port <= 65535 or not re.fullmatch("[a-z][a-z0-9_.-]{0,47}", self.agent):
            raise ValueError("expected a local port and canonical agent ID")
        if len(self.capabilities) > 64 or any(
            not re.fullmatch("[a-z0-9][a-z0-9_.+-]{0,63}", c) for c in self.capabilities
        ):
            raise ValueError("invalid capability list")

    def _request(self, operation, data=None):
        headers = {"Authorization": "Bearer " + self.token} if self.token else {}
        body = None
        if data is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(dict(data, capabilities=self.capabilities), ensure_ascii=False).encode()
            if len(body) > 65536:
                return {}
        try:
            with closing(HTTPConnection("127.0.0.1", self.port, timeout=self.timeout)) as conn:
                conn.request("GET" if body is None else "POST", "/v1/" + operation, body, headers)
                response = conn.getresponse()
                if response.status != 200 or response.headers.get_content_type() != "application/json":
                    return {}
                raw = response.read(256 * 1024 + 1)
                if len(raw) > 256 * 1024:
                    return {}
                reply = json.loads(raw)
                if (
                    isinstance(reply, dict)
                    and type(reply.get("schema")) is int
                    and reply["schema"] == 1
                    and reply.get("agent") == self.agent
                ):
                    return reply
        except (OSError, HTTPException, ValueError, RecursionError):
            pass  # Do not retry the prompt or log it.
        return {}

    def probe(self):
        """Check transport support and identity without sending any user text."""
        report = self._request("doctor")
        host = report.get("host")
        keys = ("auto_trigger", "inject", "section", "receipts")
        valid = isinstance(host, dict) and all(type(host.get(k)) is bool for k in keys)
        return dict(
            available=valid,
            agent=self.agent,
            host={k: host[k] for k in keys} if valid else {},
            capabilities=self.capabilities,
            health=report.get("health", "unknown"),
        )

    def before_message(self, message):
        """Call once for the new user message. Discard this Guide at the end of the turn."""
        if not isinstance(message, dict):
            return Guide()
        text = message.get("content")
        if (
            message.get("role") != "user"
            or message.get("type", "message") != "message"
            or not isinstance(text, str)
            or not text.strip()
            or len(text) > 8192
            or "\x00" in text
            or "<skill-engine-context " in text
            or not _size(text)
        ):
            return Guide()
        if not self.probe()["host"].get("section"):
            return Guide()
        reply = self._request("route", dict(query=text, segmented=True, limit=1))
        context = reply.get("context")
        if (
            reply.get("decision") != "select"
            or not isinstance(context, str)
            or not context.startswith("<skill-engine-context ")
            or not context.endswith("</skill-engine-context>")
            or not 0 < _size(context) <= 6000
        ):
            return Guide()
        if "section" not in reply:
            return Guide(context)
        section = reply["section"]
        if not isinstance(section, dict):
            return Guide()
        ref, count = section.get("reference"), section.get("count")
        if (
            not isinstance(ref, str)
            or not re.fullmatch("s1-[a-f0-9]{72}", ref)
            or type(count) is not int
            or not 1 <= count <= 100000
        ):
            return Guide()

        def read_part(part: str) -> str:
            """Pass only a part number or index. The route fixes all other arguments."""
            if not isinstance(part, str) or not re.fullmatch(
                r"index(?::[1-9][0-9]{0,5})?|[1-9][0-9]{0,5}", part
            ):
                return ""
            result = self._request("section", dict(reference=ref, part=part))
            body = result.get("content")
            if result.get("part") == part and _size(body) > 0 and result.get("bytes") == _size(body):
                return body
            return ""

        return Guide(context, count, read_part)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", required=True)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--capability", action="append", help="replace detection with a complete list")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--probe", action="store_true")
    mode.add_argument("--part", help="read one additional part from the current test route")
    args = parser.parse_args()
    client = Agent(
        args.port, args.agent, tuple(args.capability) if args.capability else detect_capabilities()
    )
    if args.probe:
        output = client.probe()
    else:
        guide = client.before_message(dict(role="user", content=sys.stdin.read(8193)))
        output = dict(context=guide.context, count=guide.count)
        if args.part:
            output["part"] = guide.read_part(args.part) if guide.read_part else ""
    print(json.dumps(output, ensure_ascii=False))
