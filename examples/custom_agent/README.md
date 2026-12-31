# Connect a custom agent to local skills

**English** · [简体中文](README.zh-CN.md) · [Documentation](../../README.md#documentation)

Copy [adapter.py](adapter.py) into your host application. The example uses only the Python 3.11+ standard library and connects to Skill Engine over loopback HTTP. It never starts a third-party client or sends anything to a model.

## Try it in a temporary directory

Open a separate terminal and switch to the source root. The server and client share a fresh access token for this demo. The example uses port 9317. If it's busy, use an available port throughout.

```sh
DEMO_HOME="$(mktemp -d)/engine"
export SKILL_ENGINE_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
python3 -B -m skill_engine install --home "$DEMO_HOME"
mkdir "$DEMO_HOME/skills/local-demo"
printf '%s\n' '---' 'name: local-demo' '---' '# Pre-release checklist' 'Check the test results and version number first.' \
  > "$DEMO_HOME/skills/local-demo/SKILL.md"
python3 "$DEMO_HOME/skill-engine.pyz" http --agent sample --port 9317 &
DEMO_PID=$!
```

Wait for the startup message, then run the next block in the same terminal. The first call checks the agent identity and capabilities. The second reads the demo guide. The shutdown command stops only the demo process you just started.

```sh
python3 examples/custom_agent/adapter.py --port 9317 --agent sample --probe
printf %s local-demo | python3 examples/custom_agent/adapter.py --port 9317 --agent sample
kill "$DEMO_PID"
unset SKILL_ENGINE_TOKEN
```

Expect `available=true` and `host.section=true`. HTTP returns guide text to the client. The flags `host.inject`, `host.auto_trigger` and `host.receipts` are all `false`. The second call's `context` contains “Check the test results and version number first.” For a long guide, add `--part index` to the second call to fetch the index once during the same query.

## Connect the host's pre-send callback

Bind `before_model` below to the **new user message** event. The host supplies callbacks that are valid only for the current turn. One receives reference text and the other, if available, registers a callable by name. The host controls which operations it exposes.

```python
from adapter import Agent

client = Agent(9317, "sample")

def before_model(message, add_reference, add_tool=None):
    guide = client.before_message(message)
    if not guide.context:
        return
    if guide.read_part:
        if add_tool is None:
            return
        add_tool("skill_section", guide.read_part)
    add_reference(guide.context)
```

Use a `message` object such as `{"role": "user", "content": "Compare model rankings"}`. Keep the original user message intact and add the reference text to a separate, low-priority context for this turn. The follow-up function accepts only a `part` string such as `"2"`, `"index"` or `"index:12"`. Discard the function at the end of the turn. If the host cannot expose a section tool, the example skips incomplete long guides.

By default, the adapter checks the host's `PATH` and Python modules against a fixed list. If the host uses a sandbox or restricts tool permissions, supply the complete set of capabilities actually available, as in `Agent(9317, "sample", capabilities=("node",))`. Use `capabilities=()` to declare no available tools. Detection checks only visibility. It never runs a program or grants execution permission.

If the service is unavailable, the identity differs, the response is invalid or the skill is disabled, the host continues with the original task. The example checks the identity before sending each new message. Each network operation has a default timeout of 2 seconds. Before deploying to production, review the [interface contract](../../CONTRACT.md) and where your data goes.

If your host lets the model choose among candidates, continue with [cooperative selection over HTTP](COOPERATIVE.md).
