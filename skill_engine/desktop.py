"""Desktop-only routing. Read the selected document in the logged request."""
from copy import copy
from pathlib import Path
import re
import time

from .hooks import MARK, prompt_text
from .sections import initial
from .service import Service
from .workspace import Workspace


def desktop_service(root, *, home=None, workspace=None):
    return Service(home or Path.home() / ".skills-manager", "codex",
                   model=root / ".models/mini", cache=root / ".cache",
                   workspace=workspace or Workspace(root / ".console"), source="desktop")


def route_prompt(payload, root, *, home=None, workspace=None, delivery=None):
    if not isinstance(payload, dict) or payload.get("hook_event_name") != "UserPromptSubmit":
        return
    # Transient desktop helper turns also emit this event. Only route
    # conversations with a transcript. Never open or persist this path.
    if not payload.get("transcript_path"):
        return
    prompt = prompt_text(payload.get("prompt"))
    if not prompt.strip() or len(prompt) > 8192 or MARK in prompt:
        return
    return route_text(desktop_service(root, home=home, workspace=workspace), prompt, payload.get("cwd"), delivery=delivery)


def route_text(service, prompt, cwd=None, *, delivery=None):
    if delivery is not None and (not isinstance(delivery, str) or not re.fullmatch("[0-9a-f]{32}", delivery)):
        raise ValueError("invalid delivery id")
    service = copy(service)
    # Never inherit the launch daemon's directory as the user's project.
    service.project = None
    if cwd is not None:
        if not isinstance(cwd, str) or not Path(cwd).is_absolute():
            raise ValueError("invalid project directory")
        service.project = Path(cwd).resolve(strict=True)
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 8192 or MARK in prompt:
        return
    if isinstance(getattr(service, "desktop_proof", None), str):
        from .negotiation import Gateway
        result = Gateway(service).route(prompt, service.desktop_proof, turn=delivery)
        if result["context"]:
            return {"hookSpecificOutput":{"hookEventName":"UserPromptSubmit",
                                          "additionalContext":result["context"]}}
        return
    # Delay the event until after selecting complete sections, without folding
    # rendering time into the existing route latency metric.
    metered = isinstance(service.workspace, Workspace) and service.source == "desktop"
    params = {"query":prompt, "limit":1, "read":True}
    started = time.perf_counter()
    result = service.call("route", params, record=False) if metered else service.call("route", params)
    elapsed = (time.perf_counter() - started) * 1000
    usage = {} if metered else None
    context = ""
    if result["decision"] == "select":
        executable = Path(__file__).resolve().parents[1] / "engine"
        context = initial(service, result, prompt, executable, usage=usage)
    if usage and delivery is not None:
        usage["delivery"] = delivery
    if metered:
        service.record_route(result, elapsed, prompt, usage=usage or None, turn=delivery)
    if context:
        return {"hookSpecificOutput":{"hookEventName":"UserPromptSubmit",
                                      "additionalContext":context}}
