# Sharing a local model and reading guides in sections

**English** · [简体中文](RUNTIME.zh-CN.md) · [Documentation](README.md#documentation)

## Try Hybrid Routing and Task Evaluation

From the source root, run the [hybrid demo](examples/demo/hybrid_demo.py) with Python 3.11 or later on macOS or Linux. The script copies the [four demo skills](examples/demo/README.md) into a temporary directory and runs the hybrid session in the same Python process. Keyword search works without a model, Skills Manager, a background service or agent setup.

```sh
python3 -B examples/demo/hybrid_demo.py
```

The task is to find the publication rule in `release-notes`. The script uses the reference from the initial preview to call `load_skill` and prints the returned text. Open the local URL printed in the terminal. Keep it private because it includes the console access token.

1. In **Hybrid Routing**, find **Initial preview** and **Read skill** with the same turn ID. The console lists the latest call first.
2. In **Task Evaluation**, the turn shows **First load** and **Unreviewed**. Click **Review**, choose **Required** and enter `release-notes`.
3. Check the terminal for “Return a draft without publishing it.” If the rule is present, select **Passed** and **Save review**. The task pass rate should now show 1 / 1. This review covers retrieval only. No model wrote or published a draft.

Press Ctrl+C to discard this workspace and its review. For a terminal-only check, run `python3 -B examples/demo/hybrid_demo.py --check`. It prints JSON with one turn, one read and `"evidence": "unknown"`, then exits without opening a port or recording a verdict.

## Integration options

For live hybrid turns, the host needs to use the [resident hybrid protocol](skill_engine/hybrid_runtime.py) and the console must read the same workspace. The host starts a turn with `initial`, can call `search_skills` for more candidates and uses a current reference with `load_skill`. The Routing Log shows ordinary hook and Routing Debugger requests recorded in this workspace, including hooks using `--shared-root`. Enabling semantic search alone does not create hybrid turns.

The bundled service requires macOS with `launchctl`, a library at `~/.skills-manager` and the semantic setup from `./setup.sh` (Python 3.12+). It uses the checkout’s `.venv`, MiniLM in `.models/mini` and the `.console` workspace. For hybrid turns in Codex desktop, start the service, configure the [`UserPromptSubmit` hook](desktop_entry.py) and [desktop MCP adapter](desktop_hybrid_mcp.py) with the MCP SDK, and opt in with `.console/codex-desktop/hybrid.enabled`. The demo leaves these settings untouched.

For the standard Codex desktop integration, configure `UserPromptSubmit` and `PostToolUse` separately. Other agents can share the process through `--shared-root` hooks on the same machine, under the same user account and in the same checkout. Existing adapters and agent settings stay unchanged.

From the project root, check the service status and preview the adapters. The preview neither installs hooks nor creates an adapter directory.

```sh
./engine service status
./engine connect pi kimi --shared-root "$PWD" --segmented
```

The shared service must support the new protocol. A process already running when you update the source keeps using its old code. Restart it when you're ready to switch versions. To generate standalone files for review, append `--out <new-directory>` to the second command. Pi uses `pi-extension.mjs` or `pi-session`. Kimi gets a `kimi.hooks.toml` snippet. The host still needs to load the generated files explicitly. See the [integration guide](INTEGRATION.md).

Standard installations keep their sockets in `Library/Application Support/SkillEngine` under the user's home directory. If an isolated test directory makes the socket path too long, the engine tries `.skill-engine-ipc` under the user's home directory. If that path is still too long, it uses a private directory under `/tmp`, isolated by user and home directory. Both the listener and the connecting client verify directory ownership and permissions. Each project has its own socket.

| Integration | What triggers routing | How to read more | Evidence recorded |
| --- | --- | --- | --- |
| Hybrid session | The host starts a turn | `search_skills` and `load_skill` | Hybrid calls and optional task reviews |
| Standard Codex desktop hook | A user submits a prompt in a connected desktop session | The existing read-only `engine section` command | Initial output confirmation and `PostToolUse` receipts |
| Generic hooks for Pi, Kimi, Claude Code and Codex | The host enables the corresponding extension or hook | `--segmented` generates a command for the current agent | Engine response |
| Generic filter | The host explicitly runs the filter in its request pipeline | Same as above. The host must allow the read-only command. | Engine response |
| HTTP, MCP, CLI | The client sends a request | `/v1/section`, `skill_section`, `section` | Engine response |
| Model proxy | A request passes through the proxy | The proxy continues to supply a summary or a limited amount of guide text | Engine response |

Both `clients[].host` in `connect` and `host` in `doctor` report `auto_trigger`, `inject`, `section` and `receipts` for the current integration. These flags describe what the adapter can do. Check the actual session to see whether the host loaded the adapter, whether it allows tool calls and whether the model followed a suggestion. HTTP and MCP can use the same workspace policies and follow-up protocol, but each server process manages its own retrieval model. Use local hooks to share a model.

## Per-request isolation

- The shared process reuses the MiniLM session, metadata embeddings and a bounded in-memory cache of section embeddings. Each request has its own agent, project directory and allowlist. The engine rereads the skill library, sources and policies on every request. Adapter arguments set the agent identity, and the adapter's working directory at invocation sets the project. The engine ignores identity, policy and path overrides in the prompt JSON.
- `--home` and `--workspace` must match the background process. The workspace defaults to `.console` under `--shared-root`. Shared mode rejects additional `--policy` and `--hints` arguments. Integrations that require a separate policy file can run their own hook directly. Only the current user can access the private Unix socket. Within one account, agent names select policies. They provide no operating-system isolation.
- For skills with multiple implementations, the engine detects available tools in the retrieval process's environment by default. If the host and background process have different environments, pass repeated options such as `--capability node --capability pandoc`. The explicit list replaces automatic detection. The HTTP and MCP field is `capabilities`. Use the same declaration for follow-up reads.
- A local cold start is allowed only if the adapter detects that the service is unavailable before connecting. It uses the adapter's own model settings. On a timeout or error after submission, the original task proceeds unchanged to avoid routing or counting it twice. A source, workspace or protocol mismatch never triggers a separate read that bypasses the shared process.
- HTTP and MCP servers fix the agent, workspace and project at startup. Requests cannot set `agent`, `workspace`, `cwd` or arbitrary file paths. HTTP listens only on loopback. See [HTTP and MCP](INTEGRATION.md#http-and-mcp) for token and access requirements.

## Section protocol

By default, `route` returns only match information. Use `--read` or `read=true` to read the full document if authorized. With `--segmented` or `segmented=true`, the response contains a size-limited `context` and omits `document`. Short guides fit in full. Long guides include an index and `section` metadata. Segmented mode takes precedence when both read options are present. The default context limit of 6,000 bytes includes instructions, the index, commands and selected guide text. Segmented hooks require `guide` mode and a budget of 1,536 to 32,768 bytes. A small budget may fit only the index and instructions for reading more. The sample query below asks whether service quality has declined for the latest coding models.

```sh
./engine route 'Has service quality declined for the latest coding models?' --agent pi --segmented
./engine section "$REFERENCE" index --agent pi
./engine section "$REFERENCE" 3 --agent pi
```

Replace `$REFERENCE` with the returned `section.reference`. Keep the same working directory and any `--home`, `--workspace`, `--policy` or `--capability` arguments from the initial call. You can also use the command generated in `context`, replacing the standalone `N` with the section number or index request. Follow-up commands from generic hooks include the required local paths. Check what you can share before passing context to a remote model.

| Operation | HTTP request | MCP tool | Sample arguments |
| --- | --- | --- | --- |
| Route with sections | `POST /v1/route` | `skill_route` | `{"query":"modeldial","segmented":true}` |
| View the index | `POST /v1/section` | `skill_section` | `{"reference":"<section.reference>","part":"index"}` |
| Continue the index | Same as above | Same as above | `{"reference":"<section.reference>","part":"index:12"}` |
| Read one section | Same as above | Same as above | `{"reference":"<section.reference>","part":"3"}` |

`section.count` gives the total number of sections. `section.initial_parts` lists the section numbers included in the initial response. Pass `part` as a string for follow-up reads. Each read returns only the requested section or one index page and its size in UTF-8 bytes. Standard references start with `s1-` and bind the agent, skill library, workspace, project, explicit policy path, declared capabilities, implementation, source file and content. Each read rechecks visibility and the currently approved implementation. The engine denies the read if routing is paused, the skill becomes disabled or resident, the content changes, the implementation becomes invalid or the request crosses scopes. Route again to obtain the version currently allowed. Legacy desktop references cannot be used over HTTP or MCP.

## How usage is measured

| Status | Meaning | Usage fields |
| --- | --- | --- |
| Confirmed | The dedicated desktop hook confirmed guide output. Follow-up reads have verified receipts. | `usage.count`, `injected_bytes`, `extra_bytes` |
| Returned | A generic adapter or API returned content. Whether the host used it is unknown. | `usage.returned_count`, `returned_bytes`, `returned_extra_count`, `returned_extra_bytes` |
| Unmeasured | The engine read the source document but lacks enough output evidence to classify the read. | `usage.unmeasured` |

Savings percentages use only confirmed measurements. A summary can have returned bytes even when the engine read no source bytes. Section details show up to the 128 most recent follow-up reads. Totals include older records. For usage tracking, the workspace stores only measurement metadata and reference digests. It omits tasks, guide text, headings and reusable references. Authorized follow-up reads still work if a read-only environment prevents the engine from recording usage.

In service status, `requests` counts successfully handled routes, `contexts` counts results with context and `errors` counts processing failures since startup. The legacy `injected` field counts only guide text generated by the desktop interface. Check the workspace for final confirmation. Each agent's P50 and P95 use its latest 1,024 server-side processing times. The `cache` field lists hits, misses and current entry counts separately for metadata and section embeddings. Metadata hits include both memory and local disk caches. Section embeddings stay in memory only.

Hook clients also aggregate hourly failure counts in `.console/runtime-metrics.sqlite` within the existing private working directory. `fail_open` includes `timeouts`. `fallbacks` counts cold-start attempts when the service is offline. The status report combines the current hour and the previous 23 hours without storing commands, prompts or error text. Clients skip these measurements if the database is unwritable.

## Reproducing the tests

Run these commands from a source checkout with the project dependencies and MiniLM files installed. Tests with real clients use a temporary `HOME`, skill library, workspace and background process, plus a mock model listening only on loopback. They never read existing agent settings or change user deployments. The client replay script explicitly reports a skip if the Pi or Kimi CLI is missing.

```sh
.venv/bin/python -B -m unittest discover -s tests -p 'test_shared_runtime.py'
.venv/bin/python -B -m unittest discover -s tests -p 'test_mcp.py'
.venv/bin/python -B tests/replay_clients.py
.venv/bin/python -B tests/replay_trio.py
```

`replay_trio.py` requires all three clients. It connects the Codex stdin launcher, Pi and Kimi to one process and verifies two independent records per agent, one return and one skip. All six requests share one MiniLM instance. See [Usage](USAGE.md) for confirmed desktop hook injections and receipts.
