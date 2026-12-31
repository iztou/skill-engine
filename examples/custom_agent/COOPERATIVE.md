# Cooperative skill selection over HTTP for custom agents

**English** · [简体中文](COOPERATIVE.zh-CN.md) · [Documentation](../../README.md#documentation)

Copy [cooperative.py](cooperative.py) into your host application. The client uses only the Python 3.11+ standard library. Open a `with agent.turn(message, trial) as context` block for each new user message. Finish all tool calls inside that block. Keep the original message intact and add `context` to the turn's low-priority reference area only if it is nonempty.

If the host cannot expose a tool for follow-up reads, omit `trial`. Tasks with a clear match can still receive guide text. The engine skips ambiguous tasks. A single message can contain both kinds of tasks.

## Run the full example

Run the entire block from the source root. It creates two demo skills in a temporary directory and starts a v2 server on a random loopback port. When the demo finishes, it stops the server and removes the directory. Here the host knows the sample is foil, so it explicitly selects `foil-check`. The demo makes no model calls.

```sh
python3 -B - <<'PY'
from pathlib import Path
import re, secrets, subprocess, sys, tempfile
from examples.custom_agent.cooperative import Agent

tools = {}

def trial(choose, decline, sample):
    tools.update(skill_choose=choose, skill_decline=decline)
    return tools["skill_choose"](sample, "start") == "ready"

with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp).resolve()
    (home / "skill-engine.json").write_text(
        '{"type":"directory","schema":1,"library":"skills","workspace":"workspace"}')
    for name, body in [("coating-check", "Inspect the coating."), ("foil-check", "Check the foil thickness.")]:
        folder = home / "skills" / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(f"---\nname: {name}\n---\n{body}", encoding="utf-8")

    token = secrets.token_urlsafe(32)
    cmd = [sys.executable, "-B", "-m", "skill_engine", "http", "--cooperative",
           "--home", home, "--workspace", home / "workspace", "--agent", "sample"]
    env = {"HOME": str(home), "SKILL_ENGINE_TOKEN": token}
    with subprocess.Popen(cmd, env=env, stderr=subprocess.PIPE, text=True) as server:
        try:
            banner = server.stderr.readline()
            address = re.search(r"127[.]0[.]0[.]1:(\d+)", banner)
            if not address:
                raise RuntimeError("Local server failed to start")
            agent = Agent(int(address[1]), "sample", token=token)
            message = {"role": "user", "content": "Select coating-check or foil-check."}
            with agent.turn(message) as text:
                assert not text
            with agent.turn(message, trial) as text:
                assert "Check the foil thickness" not in text
                ref = re.search(r"- foil-check: .*\n  skill_choose (c2-[0-9a-f]{48}) start", text)[1]
                guide = tools["skill_choose"](ref, "start")
                assert "Check the foil thickness" in guide
            assert not tools["skill_choose"](ref, "index")
            print("Probe, selection and callback expiration checks passed")
        finally:
            server.terminate()
PY
```

## Integrate with the host

Replace the demo's `tools` dictionary with the host's actual tool registration and dispatch mechanism for the current turn. Have the host invoke `skill_choose(sample, "start")` through the tool registered in `trial(choose, decline, sample)`. The probe uses a single-use `p2-` sample. The client must receive a `q2-` proof and `trial` must return `True` before the client sends the proof to `/v2/offer`. The callback sees only `ready` as the result. Keep samples, proofs, tokens and request logs out of model context. If the probe fails or the host doesn't recognize the tool, proceed without follow-up reads for this turn.

The model needs only the current turn's reference text and the two tools. Choose at most one candidate per group. Use `skill_choose(reference, "start")` to select and read a guide, or `skill_decline(reference)` to skip the entire group before making a selection. For long guides, reuse the same reference with `"index"`, `"index:12"` or `"3"` to read more. Only `c2-` references issued for the current task group are valid. Callbacks expire when the `with` block ends. The host should then remove the tools. Initial reference text can total up to 6,000 UTF-8 bytes. Each follow-up read can return up to 6,000 bytes. All tasks in the turn share a 12,000-byte follow-up budget.

Use a dedicated `SKILL_ENGINE_TOKEN` on the server. The client always connects to `127.0.0.1` and defaults to a 2-second timeout per network operation. `agent.alive()` checks only liveness. The `/health` endpoint cannot verify identity. The client can check the `agent` field in the `offer` response only after sending the message. Send messages only to a local port the host trusts. Continue with the original task if the connection fails, permissions change or a reference expires. Receiving guide text over HTTP confirms delivery to the host. It gives no evidence that the model read the guide.

For a host that only needs to receive clear matches, start with the [single-file HTTP adapter](README.md).
