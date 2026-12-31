"""Session-local, read-only dynamic tools for an opt-in Codex App Server client."""
from contextlib import contextmanager
from copy import copy
from pathlib import Path
import re
import secrets

from . import local_ipc
from .negotiation import Gateway


def create_slot(root):
    directory = Path(root).resolve() / ".cache" / "desktop-sessions"
    if directory.resolve() != directory:
        raise PermissionError("linked sessions folder")
    local_ipc.check_directory(directory, create=True)
    slot = directory / secrets.token_hex(16)
    slot.mkdir(mode=0o700)
    return slot


@contextmanager
def bind(root, slot, session):
    """An existing trusted command can hand just this thread to a private resident."""
    path = local_ipc.binding(Path(root).resolve(), session)
    if (slot.parent != path.parent or not re.fullmatch("[0-9a-f]{32}",slot.name)
            or slot.resolve() != slot or not 0 < len(session) <= 256):
        raise PermissionError("invalid session location")
    local_ipc.check_directory(slot.parent)
    local_ipc.check_directory(slot)
    path.touch(mode=0o600, exist_ok=False)
    try:
        path.write_text(slot.name, encoding="ascii")
        yield
    finally:
        path.unlink(missing_ok=True)


def session_instructions(context=""):
    """Static client boundary for an opt-in thread. No policy, task or routing hints.

    The app still controls filesystem access. This is guidance for an agent,
    not a substitute for enforcing permissions in the host.
    """
    boundary = (
        "In this session, the only authorized skill guides are those included in this task's "
        "context or available through its offered references. Do not look for or read other "
        "skill instructions via local files, indexes, apps, or the web, including when no guide "
        "was offered. This restriction concerns skill guides only. Normal factual sources and "
        "user-provided work materials remain available subject to the usual permissions."
    )
    return boundary + ("\n\n" + context if context else "")


def definitions():
    ref = {"type":"string","pattern":"^c2-[0-9a-f]{48}$","description":"One reference from the current task."}
    part = {"type":"string","description":"start for the initial read, index for the outline, or a page number."}
    def tool(name, description, properties):
        return dict(type="function",name=name,deferLoading=False,description=description,
                    inputSchema=dict(type="object", properties=properties,
                                     additionalProperties=False, required=list(properties)))
    return [
        tool("skill_choose", "Read a suggested local guide or one of its complete parts. "
             "Use only when the current context offers a matching reference. In this session, use only "
             "skill guides attached or explicitly offered for this task. Do not search other local "
             "indexes, apps or external copies for additional skill instructions. If no matching guide "
             "is offered, use your own knowledge or ordinary non-skill resources.",
             {"reference":ref,"part":part}),
        tool("skill_decline","Dismiss a group of local alternatives when none is relevant.",
             {"reference":ref}),
    ]


def connect(service, session):
    """Register only on a host that installed the two definitions for the same thread."""
    if service.source != "desktop" or service.agent != "codex" or not session:
        raise PermissionError("expected an isolated desktop session")
    bound = copy(service)
    bound.session_scope = local_ipc.binding(bound.workspace.root,session).name
    gateway = Gateway(bound)
    sample = gateway.call("probe",{})
    bound.desktop_proof = gateway.call("choose",dict(reference=sample["reference"]))["proof"]
    if bound.index is not None:
        bound.index.prepare(bound.router)
    return bound


def select(bound, tool, arguments):
    if tool not in ("skill_choose", "skill_decline") or not getattr(bound,"desktop_proof",None):
        raise PermissionError("unavailable reader")
    gateway = Gateway(bound,chooser_only=True)
    if not gateway.ready(bound.desktop_proof):
        raise PermissionError("expired reader")
    return gateway.call(tool.removeprefix("skill_"),arguments)
