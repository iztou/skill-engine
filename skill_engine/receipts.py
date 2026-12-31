"""Read-only validation of Codex Bash results. Never execute the supplied command."""
from hashlib import sha256
from pathlib import Path
import re
import shlex
import sqlite3

from .local_ipc import turn_key
from .sections import read_section
from .usage import write_receipt


def _commands(command, root, cwd):
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|\n()")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    tokens = []
    for word in [*lexer, ";"]:
        if not word or not all(c in ";&|\n()" for c in word):
            tokens.append(word)
            continue
        if len(tokens) == 2 and tokens[0] == "cd" and Path(tokens[1]).is_absolute():
            cwd = Path(tokens[1])
        if len(tokens) == 4 and tokens[1] == "section":
            exe, _, trace, part = tokens
            if ((exe == str(root/"engine") or (exe == "./engine" and cwd == root))
                    and re.fullmatch(r"[0-9a-f]{64}", trace)
                    and re.fullmatch(r"index|(?:index:)?[1-9][0-9]{0,5}", part)):
                yield trace, part
        tokens = []


def observe(message, root, home):
    """Count only outputs that match the permitted, version-pinned page byte for byte."""
    if message.get("hook_event_name") != "PostToolUse" or message.get("tool_name") != "Bash":
        return 0
    command = (message.get("tool_input") or {}).get("command")
    call = message.get("tool_use_id")
    output = message.get("tool_response")
    project = message.get("cwd")
    if (not all(isinstance(x, str) and x for x in (command, call, output, project))
            or len(command) > 32768 or len(call) > 256 or not Path(project).is_absolute()):
        return 0
    workspace = root / ".console"
    seen, offset = 0, 0
    for i, (trace, part) in enumerate(_commands(command, root, Path(project))):
        if i >= 16:
            break
        try:
            text = read_section(trace, part, workspace=workspace, home=home, project=Path(project))
            pos = output.find(text, offset)
            if pos < 0:
                continue
            offset = pos + len(text)
            receipt = sha256(f"{call}\0{i}".encode()).hexdigest()[:32]
            if write_receipt(workspace / "events.sqlite", trace, part, len(text.encode()), receipt,
                             turn=turn_key(message)):
                seen += 1
        except (ValueError, RuntimeError, OSError, sqlite3.Error):
            continue
    return seen
