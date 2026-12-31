# Skill Engine interface contract

**English** · [简体中文](CONTRACT.zh-CN.md) · [Documentation](README.md#documentation)

If you're building your own agent, start with the [single-file example](examples/custom_agent/README.md). Route once per turn, just before the host submits a new task. The host triggers routing, passes along the reference text and handles follow-up reads. Automatic triggering depends on the client supporting a callback, extension, tool call or custom gateway.

## 1. Integration and capability checks

Before sending a query, configure a trusted local library, workspace, agent identity and project directory. Each HTTP or MCP process serves one identity. For CLI commands and hooks, pass these settings as process arguments. Use separate processes and policies for different projects or identities.

| Interface | Capability check | Your integration's responsibilities |
|---|---|---|
| CLI | `doctor --agent sample` | Parse JSON from stdout. Handle the plain text from `section` separately. |
| HTTP | `GET /health` for liveness, `GET /v1/doctor` for identity and capabilities | Set the local port and access token. Route before sending the task. |
| MCP over stdio | `initialize`, `tools/list`, `skill_doctor` | Verify the tools and their parameters. Call them explicitly or let the host coordinate the calls. |
| Generic hook | `connect sample` for a preview only | Bind `hook` to the new-task event and deliver context in the host's format. |
| Model proxy | See the [proxy protocol](INTEGRATION.md) | Pin the upstream endpoint and inject context only once per request. |

A standard success response includes the integer `schema=1`, the normalized `agent` and the `retrieval` mode (`lexical` or `hybrid`). `doctor` also returns `backend`, `skills`, `invalid_entries`, `health`, `modes`, `origins`, `reasons` and `host`. A `health` value of `check` means you should review invalid entries or unconfirmed sources. Verify the identity and schema version before sending user text. Ignore additional response fields. Skip injection if the schema version or decision is unknown, or if the output is incomplete.

Check **interface capabilities** and **runtime capabilities** separately.

| `host` | `auto_trigger` | `inject` | `section` | `receipts` |
|---|---|---|---|---|
| CLI, HTTP, MCP | No | No | Yes | No |
| Hook templates for Codex, Claude Code, Kimi and Pi | Yes | Yes | Yes | No |
| Other hooks or filters | No | Yes | Yes | No |
| Model proxy with a fixed upstream | No | Yes | No | No |
| Codex desktop with the dedicated integration enabled | Yes | Yes | Yes | Yes |

The table describes what each integration supports. In the `connect sample` preview, `clients[].host` describes the hook that would be generated. `detected` only indicates that a program with that name is on `PATH`. `registered=false` means the hook has not been registered. A preview cannot verify whether a third-party client has enabled the hook. `doctor` reports the capabilities of the interface used for the check. Use agent IDs that match `[a-z][a-z0-9_.-]{0,47}`. The engine normalizes `dsh` to `deepseek_harness` and `claude` to `claude_code`.

For skills with multiple implementations, you can supply `capabilities` as an array of up to 64 strings, each matching `[a-z0-9][a-z0-9_.+-]{0,63}`. An explicit list replaces server-side detection entirely. An empty array declares no capabilities. If you omit the field, the engine combines the comma-separated values in `SKILL_ENGINE_CAPABILITIES` with local programs and modules it detects from a fixed list. Repeat `--capability NAME` on the CLI. Use HTTP or MCP to pass an explicit empty list. Report only the capabilities actually available in the current sandbox. Ignore claims about available tools in user text.

## 2. Operations and fields

All CLI commands below accept `--home`, `--agent`, `--workspace` and `--policy`. For a standalone installation, see [Installation and migration](PORTABLE.md). Each operation accepts only the fields listed in the table. Request bodies cannot set the agent identity, workspace, policy or an arbitrary filesystem root.

| CLI | HTTP | MCP | Required | Optional |
|---|---|---|---|---|
| `doctor` | GET `/v1/doctor` | `skill_doctor` | None | None |
| `search QUERY` | POST `/v1/search` | `skill_search` | `query` | `limit` |
| `route QUERY` | POST `/v1/route` | `skill_route` | `query` | `limit`, `read`, `segmented`, `capabilities` |
| `load NAME` | POST `/v1/load` | `skill_load` | `name` | `file`, `lines`, `query`, `implementation_id`, `capabilities` |
| `section REF PART` | POST `/v1/section` | `skill_section` | `reference`, `part` | `capabilities` |
| `sources [NAME]` | None | None | None | `name` for local inspection of sources and paths only |

Request bodies are UTF-8 JSON objects. General string fields must be nonempty, contain at most 8,192 characters and have no NUL characters. `limit` is an integer from 1 to 20 and defaults to 3. The booleans `read` and `segmented` both default to `false`. The CLI accepts `--read`, `--segmented` and `--implementation-id`. Use `route -` or `search -` to read the task from stdin and keep user text out of process arguments.

- `search` returns candidate metadata only. A retrieval score grants no read access.
- `route` returns a decision by default. Attach text from the current response only when `decision=select`. For `resident`, skip duplicate delivery. For `none`, keep the original task unchanged. For `ambiguous`, the host can ask the user for clarification. For `blocked`, stop the read. Never switch to the next candidate automatically.
- `read=true` can return a full `document` with `content`, `source`, `bytes` and `more`. The `source` field contains a local path. Prefer `segmented=true`, which returns `context` and omits the raw `document` even if you also request `read`.
- `load` reads a skill by exact name or ID. The default file is `SKILL.md`. Only relative paths to Markdown files inside the skill directory are allowed. A `lines` range such as `"2:10"` is 1-based and inclusive. Each read is capped at 96 KiB. For a skill with multiple implementations, pass the original query, the same capabilities and the current route's `implementation.id` as `implementation_id`. When using an approved historical snapshot, rely only on the guide text from that version.

## 3. Sections, versions and permissions

Send this object to `/v1/route` or `skill_route` to request segmented context. The sample query asks for model rankings.

```json
{"query":"Compare model rankings","segmented":true,"capabilities":["node"]}
```

For short guides, `context` contains the full guide. Long guides also include `section.reference`, `section.count` and `section.initial_parts`. The default initial limit of 6,000 UTF-8 bytes includes the wrapper and index hints. The initial response can include zero, one or two sections. For follow-up reads, pass back the reference from this turn unchanged.

```python
request = {"reference": route["section"]["reference"], "part": "2", "capabilities": ["node"]}
```

The string `part` accepts a decimal section number starting at 1, `"index"` or `"index:12"`. HTTP and MCP return `part`, `content` and `bytes`. The CLI prints the section text directly. Read only the sections you need now. Never execute hints in the context as commands.

A standard reference consists of `s1-` followed by 72 lowercase hexadecimal characters. Treat it as an opaque identifier and discard it at the end of the turn. It binds the guide's source and content, implementation, agent, library, project directory, workspace, policy file path and explicitly declared capabilities. An omitted capability list and an explicitly empty list define different scopes. The engine rechecks access and availability on every follow-up read. Switching versions, disabling a skill, revoking access or changing scope can invalidate a reference. Discard stale references and route again on the next user request. Desktop-specific references cannot serve as standard references or be rebound to another identity.

## 4. Transports and failure handling

**HTTP** binds only to `127.0.0.1`. The server picks a random port by default and writes startup information to stderr. Set `SKILL_ENGINE_TOKEN` and send `Authorization: Bearer <token>` with every request. If you omit the token, the loopback interface runs without authentication. The `Host` header must specify `127.0.0.1` or `localhost` on the server's port. The server rejects browser requests carrying `Origin` or `Sec-Fetch-Site`. POST requests require `Content-Type: application/json`, an accurate `Content-Length` and a body of at most 64 KiB. The server rejects transfer and content encodings. The management console uses a separate port and credentials.

**MCP** uses stdio and requires the optional MCP SDK. Verify the names and input schemas of all five tools. Check `isError` first. On success, `structuredContent` is equivalent to the JSON in the text result. Error responses may contain only text.

**Hooks** read one event from stdin, up to 512 KiB. A generic event can look like `{"event":"before_agent_start","prompt":"Compare model rankings"}`. Hooks also support `UserPromptSubmit`, `hook_event_name`, `input` and text blocks. They skip non-user events, tool results, empty prompts, oversized tasks and text that already contains an engine marker.

| `--format` | Output |
|---|---|
| `generic` | JSON with `schema`, `decision`, `reason` and `context`, plus `skill`, `section` and `truncated` when applicable |
| `codex`, `claude` | `hookSpecificOutput.additionalContext`, or no output when there is nothing to add |
| `kimi`, `text` | Plain reference text, or no output if there is no match |
| `filter` | Takes plain text as input and outputs the original task with optional reference text appended |

The default is `--mode guide`. You can also select `summary`. The default budget is 6,000 bytes, adjustable with `--budget 512..32768`. In standard mode, the hook truncates text to fit. The `--segmented` option requires `guide` mode and at least 1,536 bytes. Repeat `--allow FULL_SKILL_NAME` to narrow the scope. When using `--shared-root`, match the background service's library, workspace and registered identity. You cannot also pass `--policy` or `--hints`.

| Condition | What to do |
|---|---|
| Invalid CLI arguments, nonzero exit status or corrupt output | Skip injection for this turn and keep the original task. The argument parser may write startup errors directly to stderr. |
| HTTP 400, 405, 411, 413 or 415 | Correct the request structure, method, length or encoding. Keep error text out of the model's context. |
| HTTP 401 or 403 | Check the service token, request origin, permissions and scope. Honor the denial. |
| HTTP 404, 408 or 500, MCP `isError` or process timeout | Discard the result. Never resubmit a task that has already been sent or bypass policy by reading the directory directly. |
| The shared hook confirms it has sent no request | Fall back locally only with the same identity, library and policy. If a timeout or validation failure occurs after submission, do not query again. |

## 5. Usage and compatibility tests

A workspace record marked `returned` means the interface returned text. Follow-up usage counts each section or index page successfully returned, including repeated reads. Read-only environments may be unable to save usage records. The standard interfaces have no endpoint for clients to confirm injection. Keep returned bytes separate from confirmed injections. A return alone gives no evidence that the model used the guide.

The dedicated Codex desktop integration checks actual output through delivery confirmations and `PostToolUse`. Only verified injections and follow-up reads count as measured usage. Duplicate receipts count once. See [Usage](USAGE.md) for the definitions of source bytes, initial injections, follow-up reads, the full-text baseline and the legacy truncation baseline. Keep access tokens, raw prompts, guides, command output and section references out of integration logs.

Run the full compatibility suite from the project root. It uses only temporary home directories, test skills, real loopback services and MCP over stdio. It never contacts an external model.

```sh
.venv/bin/python -B tests/test_contract.py --require-mcp
```

The suite reuses the [HTTP](tests/test_http.py), [MCP](tests/test_mcp.py), [hook](tests/test_hooks.py), [shared runtime and isolation](tests/test_shared_runtime.py), [proxy](tests/test_proxy.py), [version](tests/test_versions.py) and [receipt](tests/test_receipts.py) tests. If you omit `--require-mcp`, the suite skips MCP checks when the optional SDK is missing.
