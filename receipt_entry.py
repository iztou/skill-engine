"""Codex Desktop PostToolUse. Inspect in memory, never output or log the tool payload."""
import sys


def main():
    limit = 256 * 1024
    data = sys.stdin.buffer.read(limit + 1)
    if len(data) > limit or b"engine" not in data or b"section" not in data:
        return
    import json
    message = json.loads(data)
    if (not isinstance(message, dict) or message.get("hook_event_name") != "PostToolUse"
            or message.get("tool_name") != "Bash"):
        return
    command = message.get("tool_input", {}).get("command")
    if not isinstance(command, str) or "engine" not in command or "section" not in command:
        return
    from pathlib import Path
    root = Path(__file__).resolve().parent
    sys.path.insert(0, str(root))
    from desktop_entry import is_desktop
    if not is_desktop():
        return
    from skill_engine.receipts import observe
    observe(message, root, Path.home() / ".skills-manager")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Neither failed measurements nor diagnostics may reach the user's model.
        pass
