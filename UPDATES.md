# Updates and recovery for skill variants

**English** · [简体中文](UPDATES.zh-CN.md) · [Documentation](README.md#documentation)

In the console, open **Skill Sources → Updates & recovery** and select the agent you connected. This page manages only confirmed groups of variants. The central library and single sources keep their existing priority and deployment checks. The engine never approves routine updates automatically.

## When an upstream source changes

1. When you open the console, the workspace establishes a baseline for each approved, readable variant whose content hash still matches. From then on, it accepts only versions you preview and confirm. If a file changed before the first check, the engine cannot recover the earlier guide. The page flags the missing baseline.
2. Routing checks only registered directories and guides. When following upstream, a clear match for a changed, disabled, missing or unverifiable variant returns `blocked` with the specific reason. Other variants in the group still work when the task clearly matches them. If the intended use is unclear, the default `stable` policy returns `ambiguous`. With the `next` policy, an unresolved request can return `blocked` if the group contains an unavailable variant.
3. Select **Review update** to inspect the line-by-line diff, path, version and rule changes. Confirm after checking the details. You need a new preview if the app updates again, a policy changes or another window saves first.
4. **Reject** marks only the current hash and leaves upstream files intact. If you are using a historical snapshot, it stays active. If you follow upstream directly, the guide awaiting review stays isolated. Disabling a variant stops both routing and follow-up reads for that variant. Re-enabling it leaves new content unapproved.
5. If a path is missing, select **Find new locations** to start a full discovery scan. This scan runs only on request. Candidates must match the original registration’s name, provider, markers and purpose. Preview and confirm a candidate before using it.

## Rollback limits

Choose a verifiable entry in **History**. A rollback switches only the guide in this workspace and keeps the current upstream location. Confirm any path relocation separately. Snapshot mode blocks scripts, assets and reference files to keep versions separate. Even an intact older guide may be incompatible with a newer app.

- The workspace keeps the last 5 confirmed versions for each combination of agent, name, provider and purpose in `versions/history/`. A path change can create a new registration. Identical guide bodies share one object in `versions/objects/`, keyed by SHA-256.
- The engine skips resources, executables and complete skill directories when making snapshots. Version directories use permissions `0700` and files use `0600`. Keep backups private because they may contain local paths and approved guides.
- Each confirmation rechecks the source, registration revision and policy. Saves run serially per workspace, and the engine replaces the registration file atomically in the same directory. On an ordinary write failure, it removes newly added objects and restores the previous history. A power loss can interrupt changes spanning multiple files.
- Variant selection and follow-up reads both recheck permissions, version and content. Enabling, approving or rolling back a variant gives it a new reference ID and invalidates old references. You can still disable the current variant if its history is corrupt.

## Console API

All requests use `POST /api/<operation>` and the local session credential issued at console startup. These endpoints are exclusive to the local management console. Model tools have no access to them.

| Operation | Parameters | Response highlights |
|---|---|---|
| `source_health` | `agent`, optional `scan=true` | Registration revision, row ID, current status, upstream status, snapshot status, hash and candidate paths |
| `source_history` | `agent, id, revision` | Historical registration IDs, timestamps, paths, versions and availability |
| `source_update_preview` | The three parameters above plus `op` | Line-by-line diff, changed fields, notices and confirmation token |
| `source_update_save` | All preview parameters plus `token` | New revision on success, HTTP 409 for a stale preview |

The supported `op` values are `accept`, `reject`, `disable`, `enable`, `relocate` and `rollback`. To relink a location, also pass the selected `candidate`. For a rollback, pass the historical `version`. The API rejects replacement paths and guide text supplied directly by callers.

Run `.venv/bin/python -B tests/benchmark_updates.py` for a read-only check against 10 locally registered Codex sample groups. It simulates hash mismatches in memory, leaves the actual skills unchanged and writes no routing records. The initial acceptance run matched 25/25 normal cases and 46/46 healthy variants in affected groups. It correctly blocked 25/25 changed variants. If you do not have that sample library, use the temporary fixtures in `tests/test_versions.py` and `tests/test_update_routing.py`.
