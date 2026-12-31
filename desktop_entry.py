"""Codex Desktop's UserPromptSubmit entry. Prefer a warm local model, preserving the cold path."""
from pathlib import Path
import json
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def is_desktop():
    # A hook can be invoked through one or more shell processes. Stop at
    # the first runtime, even if another Codex process launched a CLI.
    pid = os.getppid()
    for _ in range(5):
        if pid <= 1:
            break
        raw = subprocess.check_output(
            ["/bin/ps", "-p", str(pid), "-o", "ppid=,comm="], text=True, timeout=1)
        parent, path = raw.strip().split(maxsplit=1)
        if Path(path).name == "codex":
            return path.endswith(("/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex",
                                  "/Codex.app/Contents/Resources/codex",
                                  "/Codex.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"))
        if Path(path).name not in {"sh", "bash", "zsh", "dash", "env", "sandbox-exec"}:
            break
        pid = int(parent)
    return os.environ.get("CODEX_INTERNAL_ORIGINATOR_OVERRIDE") == "Codex Desktop"


def main():
    if not is_desktop():
        return
    limit = 512 * 1024
    data = sys.stdin.buffer.read(limit + 1)
    if len(data) > limit:
        return
    payload = json.loads(data)
    if (not isinstance(payload, dict) or payload.get("hook_event_name") != "UserPromptSubmit"
            or not payload.get("transcript_path")):
        return
    prompt = payload.get("prompt")
    if not isinstance(prompt, str):
        sys.path.insert(0, str(ROOT))
        from skill_engine.hooks import prompt_text
        prompt = prompt_text(prompt)
    if not prompt.strip() or len(prompt) > 8192 or "<skill-engine-context " in prompt:
        return
    # Import only the small transport in the common path (no NumPy or ONNX).
    sys.path.insert(0, str(ROOT / "skill_engine"))
    from local_ipc import endpoint, request, Offline, INITIAL_BYTES, turn_key, report_failure, session_root
    active = session_root(ROOT, payload.get("session_id"))
    delivery = turn_key(payload) or os.urandom(16).hex()
    try:
        session = payload.get("session_id")
        if (active == ROOT and isinstance(session, str) and session
                and (ROOT / ".console" / "codex-desktop" / "hybrid.enabled").is_file()):
            import hashlib
            from local_ipc import exchange, VERSION
            context = exchange(endpoint(ROOT), dict(
                v=VERSION, op="desktop_hybrid", thread=hashlib.sha256(session.encode()).hexdigest(),
                prompt=prompt, cwd=payload.get("cwd")), timeout=5)
            if context and len(context.encode()) <= INITIAL_BYTES:
                print(json.dumps(dict(hookSpecificOutput=dict(
                    hookEventName="UserPromptSubmit", additionalContext=context)), ensure_ascii=False))
            return
        context = request(endpoint(active), prompt, cwd=payload.get("cwd"), delivery=delivery)
        if not context:
            return
        if not isinstance(context, str) or len(context.encode()) > INITIAL_BYTES:
            raise ValueError("invalid context")
        result = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                         "additionalContext": context}}
    except Offline:
        if active != ROOT:
            # An isolated client must never fall back to production policy.
            return
        report_failure(ROOT, "codex", "offline")
        sys.path.insert(0, str(ROOT))
        from skill_engine.desktop import route_prompt
        result = route_prompt(payload, ROOT, delivery=delivery)
    if result:
        context = result["hookSpecificOutput"]["additionalContext"]
        print(json.dumps(result, ensure_ascii=False), flush=True)
        # Only acknowledge bytes actually emitted by the executable. Pending
        # measurements after an IPC timeout never appear as injected context.
        sys.path.insert(0, str(ROOT))
        from skill_engine.usage import confirm
        try:
            confirm(active / ".console" / "events.sqlite", delivery, len(context.encode()))
        except Exception:
            # The bytes were already sent. Missing measurement is not a Hook failure.
            pass


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never leak prompts or interrupt a turn on local retrieval errors.
        sys.path.insert(0, str(ROOT / "skill_engine"))
        from local_ipc import report_failure
        report_failure(ROOT, "codex", "timeout" if isinstance(exc, TimeoutError) else "error")
        print("Skill Engine: desktop context unavailable", file=sys.stderr)
