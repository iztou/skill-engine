# Compositions pilot

**English** · [简体中文](COMPOSITION.zh-CN.md) · [Documentation](README.md#documentation)

The pilot combines two skills into one standalone entry point called `ponytail-quality`. Skills Manager continues to update both originals from Git. The pilot is for Skills Manager users who already have both skills deployed in the shared directory. The public source tree omits the original guides, and the demo library leaves all skills and deployments untouched. You can start with the [isolated tests](#verification).

## Review the plan

Open **Compositions** in the regular console to see the status, sources, affected agents and paths, operation history and line-by-line diff. You can also open the plan for this pair from **Review together** in **Skill Governance**. The console only offers previews unless you specify a trusted CLI at startup. The read-only governance console, backup view and standalone skill directories have no controls for applying composition changes.

```sh
./engine console --open
./engine composition status
./engine composition preview create
```

The pilot requires two Git originals at `skills/ponytail-audit` and `skills/ponytail-review` from the same repository, branch and commit. Both must have the same shared symlink deployment scope, and neither can belong to a preset. The engine refuses to take over existing directories with the same names, deployments made by copying files, packages with unverifiable assets or explicitly disabled entries. The preview lists potential users based on known shared paths. Before switching, the engine checks the actual installation again through the CLI.

## Two review scopes

| Request | Mode | File to read |
|---|---|---|
| Review a repository, package or directory, or check for redundancy across modules | `repository` | `references/audit.md` |
| Review a PR, commit, diff or changes in the working tree | `changes` | `references/review.md` |

The standard package contains just one `SKILL.md` and two Markdown reference files. The main guide instructs the agent to produce a report only and ask for clarification first if the scope is unclear. Each reference preserves the corresponding upstream guide body byte for byte, including line endings. The main guide includes hashes of the references so updates invalidate earlier selections and section references. Content already loaded into a session cannot be recalled.

## Confirm, update and restore

- Skills Manager handles Git updates. Skill Engine compares the local originals when you open **Compositions** or select **Check again**. It never pulls changes in the background. Agents can use the deployed package natively without running Skill Engine.
- To enable writes, start the regular console with `--composition-cli` and the absolute path to a trusted Skills Manager 1.51 executable. The pilot supports only the default library and shared directory under the current `HOME`. The UI accepts only an operation name and a preview token. It cannot submit executable paths, repositories or arbitrary commands.
- The CLI also supports `composition preview <operation>` and `composition apply <operation> --confirm <preview-token>`. Use the token from that preview and the same `--composition-cli` for both calls. The supported operations are `create`, `sync`, `restore` and `recover`. Before applying a change, the engine rechecks the original IDs, Git bindings, content, release versions, deployment directories and agents using the shared directory. Changes invalidate earlier tokens.
- On first confirmation, the engine registers the local composition once and replaces both shared links within the original deployment scope. Removing a shared link affects every agent that reads it. The CLI works in steps, so there may briefly be no entry point. It never forcibly deletes edited copies. If verification fails, the engine tries to restore the previous state. If that also fails, it keeps a recovery log.
- After updating both originals in Skills Manager, select **Check again**, then **Preview update**. If the commits differ, update the remaining original to match before continuing. The engine refreshes the local package only when the combined guide content changes and always keeps its original ID. If only the commit changes, it records the new revision. Sync leaves deployments unchanged. The generated package excludes source credentials, scripts and external resources.
- **Restore** redeploys both current Git originals, preserving upstream updates. The local composition stays registered but undeployed, with its history available for reuse. Incompatible changes such as new assets prevent rebuilding. Check any new content before restoring the originals.
- **Recovery** uses the log and full directory snapshots to return to the state before an interrupted operation. If you find third-party edits, changes to the originals’ identities or deployment conflicts, preserve the files and resolve the conflicts before previewing again. No single transaction covers the CLI, filesystem and database.

Management records live in `.skill-engine/compositions/ponytail-quality/` under the selected library. The stable local source is `source/ponytail-quality/`. The `versions/` directory stores complete packages by content, and `state.json` tracks the composition, versions and latest operation. A recovery log stays in place while an operation is running. Avoid editing the generated directories directly. Skill Engine makes changes through the Skills Manager CLI and never writes directly to its database.

## Discovery and compatibility

While the composition is active, Skill Engine filters out the originals before ranking. Requests using either old name resolve to the combined entry with the appropriate mode. Original IDs and old grants can no longer read the originals. After you restore the originals, they appear in results again and the undeployed composition drops out of search. The management inventory keeps all three records. Analysis skips recommendations for the same pair while the composition is active and may suggest the originals again after restoration. Historical backups are analyzed independently of the current composition state.

Native Codex discovery sees only deployed entries. Old slash commands may stop working in the host, and references to old names in other skill guides remain unchanged. External scripts that scan the central library directly can still see the Git originals. The repository’s [discovery adapter](tools/composition_discovery.py) supports `search`, `--read` and `load`, and checks visibility through Skill Engine. Configure the adapter separately to use it. Your existing discovery entry point stays in place until you switch it. Visibility controls cannot prevent programs with filesystem access from reading files directly.

## Verification

```sh
python3 -B -m unittest discover -s tests -p 'test_composition*.py'
```

On macOS, if you have permission to use the original guides and have a trusted CLI, you can also run this integration test in a temporary library. The demo installation skips this step.

```sh
.venv/bin/python -B tools/verify_composition.py \
  --cli "$HOME/.skills-manager/bin/skills-manager-cli" \
  --skills "$HOME/.skills-manager/skills" \
  --codex "$(command -v codex)" --browser
```

The integration test uses macOS `sandbox-exec`. It copies only the two original guides and the CLI, sets up an isolated `HOME`, Git configuration and library, restricts CLI and Codex writes to the temporary directory and blocks outbound connections. Both sources point to the same temporary Git repository. The optional `--browser` check requires Chrome and a Playwright installation that Node.js can resolve. Use `--screenshots <new-directory>` to save screenshots. The `--codex` check only queries the local skill list. The `--catalog` option reads only library metadata to replay rankings. If you omit `--model`, the test uses lexical search. The basic test requires only `--cli`, `--skills` and Git.
