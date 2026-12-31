# Managing skills from multiple sources

**English** · [简体中文](SOURCES.zh-CN.md) · [Documentation](README.md#documentation)

Skill Engine groups sources that share a skill name under one skill. If the central library has a matching entry, the skill keeps its original ID, tags and policies. Skills found only in external sources use `source:<name>`. Search uses the active version’s description. The guide and reference files come from the same directory.

For an ordinary directory source, the next request reads the current files. There is no version history to roll back. [Updates and recovery](UPDATES.md) provides review and rollback to approved versions only for registered groups of skill variants.

## Routing between variants of the same skill

In **Skill Sources → Auto-discover**, select **Routable** and open **Compare**. **Test routing within this group** checks only which variant the engine would choose. The test creates no registrations or routing records. A full search must first match the skill group. Select **Preview group registration**, then **Confirm group registration** to register the group in the current workspace for the selected agent only. **Select only this** still uses the normal single-source import. Test a full task in the **Routing Debugger** or remove the whole group under **Registrations**. You cannot edit variants individually within a group. Original files stay in place.

The engine treats each group as one search candidate. Task intent determines which group to consider. Within the group, the engine checks the user’s explicit purpose first, the target agent’s preferences second and runtime capabilities last. Routing stops if an explicitly requested variant lacks a required capability. If neither the task nor the host indicates a preference, the environment must uniquely identify a variant with explicit dependencies before the engine will load it. The engine injects no guide text if the task matches multiple purposes, several variants are equally viable or none is available. Confirmed routing events retain the source and version. Only the response to the request includes the detailed reasons for the choice.

### Runtime capabilities

Leave **Runtime capabilities** blank in the console to use the environment visible to the engine process. Detection checks a fixed list of command names and Python package locations. It never runs third-party commands, imports third-party packages or probes the network. For tools private to the host, add comma-separated capability IDs to the `SKILL_ENGINE_CAPABILITIES` process environment variable. HTTP, MCP and the console can also supply a complete `capabilities` array for a single request, overriding automatic detection. An empty array explicitly declares that no capabilities are available. Naming a tool in the prompt expresses intent only. Caller-reported capabilities help match variants. Authentication, authorization and dependency health still require separate checks.

After registering `tencent-docs-sheet-generation`, simulate two environments for the same task of creating a workbook in Tencent Docs. Use the same Chinese query in both commands to isolate the effect of the available tools.

```sh
./engine route --workspace .console --agent codex '腾讯文档生成工作簿' --capability openpyxl --read
./engine route --workspace .console --agent codex '腾讯文档生成工作簿' --capability sheet-agent --read
```

You can repeat `--capability` on the CLI. When using `load` to read the guide or a reference file, pass the original `--query`, the same capabilities and the `--implementation-id` from the selection. The corresponding HTTP and MCP fields are `query`, `capabilities` and `implementation_id`. The engine rechecks the policy, directory, guide hash and variant identity. Any mismatch blocks the read. Prefer one `route` request with `read` enabled. The generic hook automatically checks the variant on follow-up reads. Restart any processes still running the old code.

### Scope of the routing rules

During discovery, local rules in [variant_rules.py](skill_engine/variant_rules.py) check each skill’s name, provider, distinctive guide text and any required path conditions. Task recognition combines English and Chinese phrases with existing search logic. After registration, routing selects only among verified variants and skips directory scans. The engine never generates rules automatically for unknown skills or indistinguishable copies. New providers and purposes require additional rules and tests.

Existing source priorities and conflict policies still apply. A group of variants cannot override the central library, a project source or another active source. Groups are scoped per agent. Each registration pins the SHA-256 hash of `SKILL.md`. When following upstream, the engine isolates a variant if the guide changes, the source becomes unavailable or a stale cache marker appears. It never silently substitutes another variant. Other verified variants in the group remain available for tasks that clearly match them. After checking the sources again, you can remove the old group and register it again. The guide hash excludes supporting files. The engine does not verify publisher signatures.

## Comparing and choosing sources with the same name

Open **Skill Sources → Auto-discover**. At the top of the page, check the number of groups with duplicate names and the number of sources awaiting review for the current agent. Filter by **Recommended**, **Kept existing** or **Needs review**. Select **Compare** on a row to see the reasoning, version, resolved directory and other candidates. The grouped results are also available on narrow screens.

- **Select recommended** selects up to 100 recommendations within the current filters. It preserves any alternatives you manually selected for the same names. The import preview flags selected alternatives again. Changing filters preserves your selections. Use **Selected** to review the full batch before confirming.
- **Kept existing** means no new registration is needed. The engine gives priority to an existing verified active source or a Codex system entry so that another copy with the same name cannot override your choice. Existing path conflicts and disabled policies prevent new read access.
- **Needs review** includes sources the engine cannot compare reliably. It compares versions only for the same skill within the same release system. For different plugin directories, check the repository, author, plugin name and manifest version for the target agent. Directory and skill versions appear separately. When evidence is inconclusive because of tied versions, prereleases, conflicting authors or stale cache markers, the engine never guesses from modification times or guide length.
- When Open Design’s main directory and official example appear together, the engine first checks the paths and example manifest in the same app. It ignores differences in the `featured` display-order field and line endings. If the guide and supporting files match, it collapses only the example entry and retains its original path for review. If the guide matches but assets differ or cannot be fully verified, it recommends the main directory and keeps the alternative. Differences in instructions or descriptions trigger a content comparison.
- For WorkBuddy, the built-in version must match the only copy of the same plugin without a stale cache marker. The engine gives the built-in directory priority after checking the plugin ID, plugin version, skill version and guide body. All checks use local files. They neither verify publisher signatures nor run the skills.

Recommendations affect only discovery and import previews. No background task adds or removes registrations, changes priorities, installs plugins or alters deployments. Registration requires your confirmation.

## Comparing content

In **Skill Sources → Auto-discover**, select **All comparisons**, **Content match** or **Unresolved**, then open **Compare**. Review the descriptions, headings, content groups, distinctive terms and supporting file counts. Within a single comparison of sources sharing a name, the same content group number means the guide bodies match after removing front matter and normalizing line endings. Distinctive terms appear in some versions only. Their presence cannot establish that a feature works.

This step covers groups of 2 to 24 candidates with the same name when source and version rules leave the choice unresolved. The engine skips content recommendations if the target policy restricts access, there is already an active source or there are multiple direct entry points. Both the recommendation and the alternatives remain available. Preview and confirm before registering.

- When a directory guide and an actual workflow appear together, the engine checks installation instructions, common subject terms, procedural sections and script entry points. It can recommend a workflow only if exactly one implementation matches. Execution and upstream authenticity remain unverified.
- A main release and example from the same app must match the expected directories and example manifest. The engine compares guide bodies, line breaks in ordinary paragraphs, script entry points and, for certain templates, safeguards for the example’s identity and instructions for communicating with the host. Content recommendations keep alternatives visible.
- The engine distinguishes an agent-specific variant of a plugin from its generic variant. For the main Codex runtime it also checks the manifest, author, directory version and guide reference conventions. This recommendation applies only to Codex.
- Explicit restrictions on model invocation, unverifiable workflow dependencies and different purposes require human judgment. File counts cover only `scripts`, `reference` and `references`. The scan checks up to 32,000 directory entries, 512 files per source and 8 levels of depth. Symlinks and other uncertainties produce an **Unverified** result. The engine extracts common `scripts/` filenames from the guide and checks that those files exist. Script behavior and installed dependencies remain unchecked.
- The local console receives limited descriptions and section headings for comparison. The engine never sends full guides to external services for comparison. These comparisons run only during discovery and confirmation, leaving routine routing unchanged.

## Automatic discovery and bulk import

Select the target agent in **Skill Sources**, then click **Auto-discover**. The selected agent determines the registration scope. The scan lists sources provided by local agents, apps and plugins. Scanning and previewing are read-only. They never run skill scripts or install dependencies. Routine routing never triggers a scan.

1. Filter by type, provider or status, or search by skill name, version or path. **Details** shows the resolved directory and all entry points.
2. The selection starts empty. Select items across pages manually or click **Select filtered imports**. Each batch can contain up to 100 items. **Select recommended** works independently of regular bulk selection. An ordinary import can include only one candidate per name per batch. Groups of variants have a separate preview. Switching agents or rescanning clears the selection.
3. Use **Selected** to review the batch and set its priority. Click **Preview import** to check the target agent, providers, versions, directories and expected source changes. Once you trust the sources, click **Register**. **Back to selection** makes no changes.
4. Edit or remove individual registrations under **Registrations**. A new scan marks registered sources. Regular bulk imports register external sources for the selected agent only, with each trusted root limited to the resolved skill directory you chose. Use **Edit** to set a project scope. Recheck the source after a version directory moves. A plugin cache shows only that the files exist. Tools, authorization and services still depend on the original app.

### Scan boundaries and deduplication

- The scanner checks `skills` and `plugins` under hidden tool directories in your home directory, skill directories under `~/.config`, `~/.local/share` and `~/Library/Application Support`, and common nested paths such as those used by Pi. On macOS it checks resource directories of apps installed directly in `/Applications` and `~/Applications`, plus the verified ego lite entry. It never traverses your entire home directory, unpacks app archives, indexes online marketplaces or reads arbitrary project directories.
- The scan descends up to 4 levels in agent directories and 8 in plugin and app directories. Overall limits are 32,000 subdirectories and 6,000 entry points. Each skill directory needs its own `SKILL.md` with a valid name and format under the engine’s rules. The guide body is limited to 96 KiB. Invalid sources and links outside permitted roots cannot be imported. Use **Add source** for nonstandard layouts.
- Links resolving to the same directory are merged. For byte-identical main guides, the scanner also compares supporting files. Copies stay separate when content differs or verification is incomplete. Supporting file comparisons are limited to 256 items and 4 MiB per copy. Regular comparisons and checks of examples with matching names each have a 64 MiB budget. Complex packages with hidden entries or symlinks stay separate as a precaution.
- Discovery, preview and confirmation all use authenticated local console endpoints. The browser cannot send arbitrary paths to the scan endpoint. Confirmation repeats the scan and validates the candidates, `SKILL.md`, target policy and registration revision. Rescan if a source changes or the preview expires. The engine writes the entire batch atomically to the current workspace. Existing deployments and other agents’ settings remain unchanged.

## Editing sources in the console

In **Skill Sources**, select the agent at the top right, then click **Add source**. Enter the skill name exactly as it appears in `SKILL.md`, along with the provider, directory and priority. For a new external source, the trusted root defaults to the skill directory. If a stable link tracks versions, set the root to the smallest trusted directory containing the actual version directories. New registrations apply only to the selected agent by default. Selecting **All agents** also includes future identities.

Click **Verify & preview** to see the resolved path, version, scope, expected source changes and conflicts. The preview covers known agents and relevant project directories in this workspace. It shows which source would be selected. For actual requests, the engine still checks whether the skill is enabled and whether policy allows it. Save only if you trust the content in that directory. Checks of the path, name and version cannot establish that the guide itself is trustworthy.

**Registrations** lists every custom source, including those for other agents, those outside the current project and paths that no longer work. Edit, reprioritize or remove a source here. You can also start editing from the source details under **Active sources**. Removal affects only the registration and preserves files and deployments. The central library and the built-in ego lite source are read-only here. Their respective apps manage them. These controls are also available on narrow screens.

Before each save, the engine checks the target and preview again. If another window saves first, a link changes target or the preview changes, refresh and confirm again. The engine writes a temporary file in the same directory and replaces the registration file atomically. It keeps the previous version of a nonempty file as `sources.toml.bak` in the workspace. Rewriting may change comments and formatting. Connected entry points using this workspace pick up the new registrations on their next request without a restart.

## Checking active sources

Select an agent in **Skill Sources**, filter by **Multiple sources** and open **Details** for `ego-browser`. The commands below inspect sources, policy and a file excerpt. They leave skill files, source registrations and deployments unchanged. When a workspace is in use, the engine may create or migrate `console.sqlite` and `events.sqlite`, register the calling agent and log a read. For existing usage statistics alone, use [read-only governance](GOVERNANCE.md).

```sh
./engine sources ego-browser --agent codex --workspace "$PWD/.console"
./engine doctor --agent codex --workspace "$PWD/.console"
./engine load ego-browser --agent codex --workspace "$PWD/.console" --file references/mcp.md --lines 1:2
```

## How the engine selects an active source

1. The engine reads the Skills Manager central library, built-in app adapters and sources explicitly registered in the current workspace. It resolves them on each request without scanning the entire machine or automatically trusting project files.
2. Only registrations in scope for the current agent and project qualify. Project sources take precedence, followed by external apps and then the central library. Within a tier, the highest numeric `priority` wins. Values range from 0 to 999. A tie for the highest priority triggers a warning. Saving the tie blocks the skill. The default is 0. Legacy `preferred = true` counts as 1, and an explicit number takes precedence. Versions are used only for display and comparison.
3. The engine checks deployment paths with the same name. All observed links must point to the selected directory. It blocks the skill if targets differ, a duplicate name remains unresolved within a tier, a registration points outside its trusted root, a path is invalid or the skill identity fails verification. This prevents silent version changes. Skills with verified deployments default to resident. Skills with no observed deployment default to on-demand reads. Central library deactivation, explicit disabling and existing Codex on-demand exceptions still apply.
4. Routing records include source type, provider and version. Historical rows stay intact, and unknown versions remain blank. Full paths appear only in source diagnostics and explicit document read results. The request entry point and skill source are separate fields.

## The ego-browser skill bundled with ego lite

When using the default Skills Manager library, the engine checks `~/.local/share/ego/ego-skills`. The resolved path must be `/Applications/ego lite.app/Contents/Frameworks/ego Framework.framework/Versions/<numeric-version>/Resources/ego-skills/ego-browser`. The engine also checks the name and version in `SKILL.md`. These checks cover only the directory and metadata. The app signature remains unverified. The built-in reference version is 2.3.1. After an app upgrade, the next request resolves the stable entry again and flags any version change. If the installation layout changes, review the trusted root again. To disable built-in detection, set `ego_lite = false` at the top level of the workspace file. Deployments that still point to the app will show path conflicts again.

## Source file compatibility

Custom rules apply only to processes using that workspace. The console and desktop service share the project’s `.console/sources.toml`. Use `--workspace` to share that workspace with the CLI, HTTP or MCP. Standalone installations default to the [target installation’s workspace](PORTABLE.md#which-library-and-workspace-does-each-launcher-use). The console maintains this file automatically. The original [TOML template](examples/sources.toml) is available for existing integrations.

- Set `kind` to `external` or `project`. Each entry needs `name`, `provider`, `root` and `path`. Use a short provider name because it appears in routing records. Use absolute paths or paths starting with `~/`. Set `root` to the smallest practical trusted directory using its real path. The `path` may use a stable link to a skill folder inside that directory.
- `SKILL.md` requires front matter delimited by three hyphens and a single-line `name`. A single-line `description` and `metadata.version` are recommended. If you set the optional reference `version`, the front matter must contain a recognizable version. Reads are limited to Markdown inside the skill directory, up to 96 KiB per read.
- Omitting `agents` includes every caller identity. A project source applies only when the working directory is inside `root`. The desktop hook uses the event’s `cwd` and skips project sources if it is missing. Other entry points use their launch directory. The console shows results for its own launch directory.
- Only the console API accepts source changes, and it requires a local session token. The public routing API and MCP expose no editing operations. Maintain registrations only in workspaces you control. The registration file is limited to 1 MiB. A malformed file causes requests for that workspace to fail, and the desktop hook lets user input through. If a single skill path fails, the other skills remain available.
