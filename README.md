# Skill Engine

**English** · [简体中文](README.zh-CN.md) · [Documentation](README.md#documentation)

**Manage your agent skills locally. See which guide each agent uses, why it was chosen and what would break if you removed it.**

Three sources provide `release-notes`. Which copy does Pi read? You rarely select `upgrade-guide` directly. Does another skill still need it? Skill Engine brings source versions, dependencies and routing history into one console so you can decide what to keep, load on demand or disable.

[v1.1.0rc13 pre-release](https://github.com/iztou/skill-engine/releases/tag/v1.1.0rc13) · macOS / Linux · [MIT](LICENSE) · [Try it offline](#try-it-offline) · [Use your own library](#use-your-own-library) · [Data and privacy](#data-and-privacy)

## Download and install

**[Download the single-file app (skill-engine.pyz)](https://github.com/iztou/skill-engine/releases/download/v1.1.0rc13/skill-engine.pyz)** · [Python wheel](https://github.com/iztou/skill-engine/releases/download/v1.1.0rc13/skill_engine_local-1.1.0rc13-py3-none-any.whl) · [SHA-256 checksums](https://github.com/iztou/skill-engine/releases/download/v1.1.0rc13/SHA256SUMS)

On macOS or Linux with Python 3.11 or later, open a terminal in your download folder. For a fresh install, run these two commands. No Git clone required.

```sh
python3 skill-engine.pyz install --home "$HOME/.local/share/skill-engine"
python3 "$HOME/.local/share/skill-engine/skill-engine.pyz" console --open
```

The console opens in your browser with an empty library. [Add your first skill](PORTABLE.md#why-does-a-new-installation-show-zero-skills) to get started. Press Ctrl+C to stop the server. Run just the second command to reopen it. Already installed? See [backup and upgrade instructions](PORTABLE.md#backup-restore-and-migration).

<details>
<summary>Install the wheel in a Python virtual environment</summary>

If you prefer a virtual environment, use this method instead. Download the [Python wheel](https://github.com/iztou/skill-engine/releases/download/v1.1.0rc13/skill_engine_local-1.1.0rc13-py3-none-any.whl) and run these commands in your download folder.

```sh
python3 -m venv .engine-env
.engine-env/bin/python -m pip install --no-index --no-deps ./skill_engine_local-1.1.0rc13-py3-none-any.whl
.engine-env/bin/skill-engine install --home "$HOME/.local/share/skill-engine"
python3 "$HOME/.local/share/skill-engine/skill-engine.pyz" console --open
```

</details>

## Feature tour

| Workspace | Monitoring & testing |
| --- | --- |
| [Overview](#overview) · See which skills get used | [Routing Log](#routing-log) · Trace a decision |
| [Agent Setup](#agent-setup) · Connect a client | [Usage](#usage) · Measure context in bytes |
| [Skill Policies](#skill-policies) · Set rules per agent | [Hybrid Routing](#hybrid-routing) · Follow searches and reads |
| [Skill Sources](#skill-sources) · Resolve duplicate names | [Task Evaluation](#task-evaluation) · Spot missed or unnecessary reads |
| [Skill Governance](#skill-governance) · Check dependencies before cleanup | [Runtime & Tuning](#runtime--tuning) · Simulate a policy change |
| [Compositions](#compositions) · Share an entry and keep Git updates | [Routing Debugger](#routing-debugger) · Test a prompt |

All 12 screenshots come from the running local console. A standalone installation opens 11 pages. Hybrid Routing and Task Evaluation need [hybrid session records](RUNTIME.md#try-hybrid-routing-and-task-evaluation). **Compositions** requires a compatible Skills Manager library. We used isolated sample libraries, test clients and replayed activity to show what each view looks like with data. The figures illustrate the examples and will vary with your workload.

### Overview

**See which skills were selected and how often their text was read.** Filter by agent, source, traffic type, feedback or date range. The chart separates matches from other requests. The ranking shows the most frequently matched skills. Open **View all records** to investigate an individual request.

In this seven-day replay, 55 of 67 requests matched a skill. Only 42 read a guide. The other 13 matched a skill the agent already had in context. To check whether the selections helped, review feedback and [Task Evaluation](#task-evaluation).

![Overview showing seven days of routing, 55 matches, 42 guide reads and release-notes at the top of the ranking](screenshots/overview.png)

### Agent Setup

**Generate an integration for each client you want to connect.** Each card lists the capabilities of that integration, such as automatic triggers, context injection, section reads and receipts. You can generate a hook, extension or command-line entry point and pause routing for one agent at a time.

Here, Codex has generated files. Claude Code is on the system path and still needs an integration. To activate a generated integration, load it in the client or launch a task through it. Skill Engine leaves client settings untouched. [Integration guide](INTEGRATION.md) · [Custom agent example](examples/custom_agent/README.md)

![Agent Setup showing six agent profiles, detected clients, generated integrations and supported features](screenshots/agents.png)

### Skill Policies

**Decide how each agent should use a skill.** Search by name, description or tag. Select multiple rows to apply a policy in bulk. **Inherit** removes the override. The table shows the effective mode and the reason for it.

For Codex, `change-review` is resident, `release-notes` loads on demand and `bug-report` is disabled. Pi can still use `bug-report`. Use **Resident** when the host already supplies the guide, so the router can skip sending it again. These rules affect requests through this workspace and leave deployments on disk unchanged.

![Skill Policies for Codex with resident, on-demand and disabled skills and two rows selected for bulk editing](screenshots/policies.png)

### Skill Sources

**Find the exact version an agent will read.** Use **Auto-discover** to find candidate directories or add a trusted source manually. Set its agent scope and priority, then review the paths, versions and affected agents before saving.

Pi has three sources for `release-notes`. The winning version is `2.1` from `Product Docs`. Open **Details** to compare alternatives and deployment paths. For ordinary directories like this one, the next request reads the current files. There is no version history to roll back. Only registered groups of skill variants support review and rollback to approved versions in **Updates & recovery**. [Source selection](SOURCES.md) · [Updates and recovery](UPDATES.md)

![Skill Sources showing three release-notes providers for Pi with Product Docs version 2.1 selected by priority](screenshots/sources.png)

### Skill Governance

**Check who depends on a skill before you remove it.** The read-only scan compares guides, scripts, supporting files, references and deployments. It flags identical copies, overlapping workflows and dependencies that need protection. For each cleanup suggestion, look for three answers. **Why change it? What would take over? What might you lose?**

In the four-skill demo, `release-notes` calls for `upgrade-guide` when a change breaks compatibility. The scan marks `upgrade-guide` as **Keep** and **Protected**. It never deletes files. Similarity helps prioritize review, but cannot establish whether a model has mastered a skill. [Governance reports](GOVERNANCE.md) · [The three review questions](GOVERNANCE.md#three-questions-for-cleanup-recommendations)

![Skill Governance showing four skills with upgrade-guide protected because release-notes depends on it](screenshots/governance.png)

### Compositions

**Give two related skills one entry point while keeping both Git sources updatable.** The current pilot combines `ponytail-audit` and `ponytail-review` into `ponytail-quality`. It picks the guide for a repository-wide review or a review of specific changes. This page appears only with a compatible Skills Manager library.

Check the two sources, every agent using the shared directory and the paths that would change. After confirmation, only the combined entry is deployed there. Skills Manager can still update each original. Preview the diff before syncing the combined entry, or restore both current originals. The console defaults to preview only. Applying changes requires a trusted management CLI and explicit confirmation. [Pilot requirements and recovery](COMPOSITION.md)

![Compositions preview with the two Git sources, the proposed ponytail-quality entry and its shared deployment scope](screenshots/composition.png)

[Back to the feature tour](#feature-tour) · [Try the offline demo](#try-it-offline)

### Routing Log

**Trace a match, a miss or a blocked request.** Filter by skill name, agent, decision or loading mode. Open **Details** to check the source and bytes read. Mark a correct match, a wrong skill, an unnecessary trigger or a missed skill.

Compare the two `release-notes` rows. Codex read the local directory copy, while Pi used `Product Docs`. The log stores metadata for the most recent 10,000 requests and omits prompts and guide text. Recording feedback leaves your policies unchanged. [Records and feedback](OBSERVABILITY.md)

![Routing Log showing Codex and Pi reading different release-notes providers alongside a resident match, a miss and a block](screenshots/records.png)

### Usage

**Check whether reading sections saved any context after follow-up reads.** Compare the measured total with either **Full text** or the **Legacy 12,000 B cap**. The per-skill table shows where the difference came from.

In this replay, 25 confirmed injections used 30,456 B. Four follow-up reads added 4,855 B, bringing the total to **35,311 B**. Sending every guide in full would have used 169,896 B. All 134,585 B of savings came from `export-checklist`. Returns without injection receipts appear separately and are excluded from savings. The units are UTF-8 bytes. Token counts and billing depend on the model and provider. [Measurement rules](USAGE.md) · [Section reads](SEGMENTS.md)

![Usage showing 35,311 bytes delivered, 134,585 bytes saved on export-checklist and unconfirmed returns outside the total](screenshots/usage.png)

### Hybrid Routing

**Follow a turn from candidate preview to the sections the agent actually read.** An agent can search again when its first list lacks a useful candidate. Each row shows the operation, section, result, bytes returned and engine latency.

In one turn, the agent requested section 1 of `release-notes` three times. **Repeat skipped** returned a 41 B notice and saved 662 B. The two **Cache hit** rows each returned the full 703 B. Ordinary hooks and Routing Debugger requests appear in the [Routing Log](#routing-log). Run `python3 -B examples/demo/hybrid_demo.py` to [create a hybrid turn](RUNTIME.md#try-hybrid-routing-and-task-evaluation) and inspect the preview and read.

![Hybrid Routing showing an initial preview, a follow-up search and three reads of the same section with one shortened response](screenshots/hybrid.png)

### Task Evaluation

**Check task success separately from skill selection.** Use automated checks or manual review to mark what a turn needed and whether it succeeded. A turn with no reads stays pending until reviewed. A guide already present in context has its own category.

Seven of eight turns passed. Of the five that needed a fresh skill read, one missed `upgrade-guide`. Of the two that needed no skill, one still read `bug-report`. The remaining turn already had its guide in context. This replay used no external model. Missing token counts and comparisons appear as `N/A`. In the [hybrid demo](RUNTIME.md#try-hybrid-routing-and-task-evaluation), check the publication rule printed in the terminal and save a manual review of that turn.

![Task Evaluation showing seven passes in eight turns, one missed upgrade-guide read and one unnecessary bug-report read](screenshots/evaluation.png)

### Runtime & Tuning

**Try a policy change against a task before changing a deployment.** For each enabled agent, the engine looks for routine requests on at least 14 distinct days in the past 90 days. It then uses frequency, measured usage and feedback to suggest policies. Tests, debug requests and unclassified activity do not count toward the threshold.

Codex matched `release-notes` 19 times across 15 active days, making it a **Core resident** candidate. Choose **Simulate** to compare routing decisions and initial bytes under both modes without saving any changes. Direct calls by the host can bypass the engine, so a skill with no recorded activity may still be in use. [Recommendation rules](OBSERVABILITY.md#how-the-engine-prioritizes-recommendations)

![Runtime and Tuning showing the active-day threshold, feedback and a Simulate action for each Codex recommendation](screenshots/insights.png)

### Routing Debugger

**Try a prompt and see why one skill ranks above another.** Select an agent, enter a task and optionally enable **Read the on-demand guide**. Open **Decision details** to inspect matching terms, task intent, the score gap and thresholds. The debugger makes no external model calls and runs no skill scripts.

> Write release notes for the new Markdown export feature. Explain who benefits and how to upgrade.

The task mentions both release notes and an upgrade. With the four demo skills and keyword search, `release-notes` scores 120 and `upgrade-guide` scores 15. The scores rank candidates and do not measure the probability of success. Try changing the wording or the selected agent and compare the results.

![Routing Debugger showing the English task, matched terms and the scores of 120 for release-notes and 15 for upgrade-guide](screenshots/routing.png)

[Back to the feature tour](#feature-tour)

## Try it offline

Run these commands from the source root on macOS or Linux. They open a temporary workspace with the [four bundled demo skills](examples/demo/README.md). You need Python 3.11 or later. No model, API key or Skills Manager installation is required.

```sh
SE_HOME="$(mktemp -d)/engine"
./setup.sh --standalone --home "$SE_HOME" --library "$PWD/examples/demo/skills"
SE_APP="$SE_HOME/skill-engine.pyz"
SE_WORK="$SE_HOME/workspace"
python3 "$SE_APP" console --open
```

The console opens in English. Use the language menu in the upper right to switch to Simplified Chinese. The tab remembers your choice. Switching reloads the current page, so export any governance choices you want to keep first. Skill names, file contents and user input stay in their original language.

1. In **Routing Debugger**, select **Generic Agent**, paste the [sample prompt](#routing-debugger) and click **Run search**. Then find the debug request in **Routing Log**.
2. In **Skill Governance**, open `upgrade-guide` in the skill inventory and inspect the reference from `release-notes`.

A new workspace starts without the extra guides or recorded activity in the screenshots. In another terminal, try [six offline routing cases](QUALITY.md#run-the-offline-demo) or [Hybrid Routing and Task Evaluation](RUNTIME.md#try-hybrid-routing-and-task-evaluation). Each demo uses its own temporary workspace.

The launch link contains a temporary access token. Keep it private. Press Ctrl+C to stop the console. In the same shell, you can also run the CLI or open a read-only view.

```sh
python3 "$SE_APP" doctor
python3 "$SE_APP" route release-notes --read
python3 "$SE_APP" governance
python3 "$SE_APP" console --governance-only --open
```

Look for `backend` set to `directory` in the `doctor` output. The read-only console shows just **Skill Governance** so you can inspect a library or backup independently.

## Use your own library

| Starting point | What to do |
| --- | --- |
| A folder containing `skill-name/SKILL.md` directories | Start with a fresh `SE_HOME` and pass the absolute path of your skill library to `--library`. The standalone app remembers it. [Installation and migration](PORTABLE.md) |
| A library compatible with Skills Manager 1.51 | From the source root, run `python3 -B -m skill_engine governance` to inspect the central library in read-only mode. Run `python3 -B -m skill_engine console --open` for the full console. [Upstream verification and backups](GOVERNANCE.md) |
| An existing agent | Try the [loopback HTTP example](examples/custom_agent/README.md) or choose a [hook, MCP server or proxy](INTEGRATION.md). Enable only the integration you need. |

`--home` points to the installation root. `--library` points to the skill directory. Standalone setup creates a separate configuration and workspace. It leaves client registrations, hooks and deployments alone.

## Optional semantic search

The base engine uses the Python standard library, keyword matching and rules. To add the local semantic model or the MCP SDK, run the following from the source root. Running `./setup.sh` without arguments uses the network to install dependencies and download about 129 MiB of pinned model files with checksum verification. The pinned semantic dependencies require Python 3.12 or later. We recommend uv or Python 3.13.

```sh
./setup.sh
./engine governance --home "$SE_HOME" --workspace "$SE_WORK" --model "$PWD/.models/mini"
./engine search "Summarize release changes and upgrade steps" --home "$SE_HOME" --workspace "$SE_WORK"
```

These commands reuse `SE_HOME` and `SE_WORK` from the offline demo. If you chose a custom workspace, set `SE_WORK` to the `workspace` path returned by the installer. Search respects the same disabled skills and governance reads usage from that workspace. The `./engine` launcher supplies the local model to `search`, `route` and `console`. For `governance`, opt in with `--model`. The application version is `1.1.0rc13`, the governance analysis version is `1.4` and the default routing policy is `stable`. [Historical evaluations and limitations](QUALITY.md)

## Data and privacy

| Operation | What happens to your data |
| --- | --- |
| Local search and read-only governance | By default, processing stays on your machine. Scans do not call a model service or execute scripts from the skills being inspected. Reports can contain paths, descriptions and excerpts. |
| Upstream verification | `--online` checks candidate repositories and revisions using Git. Only `--search-github` also searches by skill name. |
| Agent integrations and proxies | A hook can add selected reference material to a model conversation. A configured proxy sends the original request and selected context to the upstream provider. Summary mode limits only the added context. |

Load only skills you trust. The HTTP service binds to loopback. Set `SKILL_ENGINE_TOKEN` to protect access. [Security](SECURITY.md) · [API contract](CONTRACT.md) · [Shared runtime](RUNTIME.md)

## Development and distribution

```sh
python3 -B -m unittest discover -s tests
python3 -B build_zipapp.py
```

The second command builds `dist/skill-engine.pyz`. The source tree ships without prebuilt packages. See [Build and verification](RELEASE.md) for release artifacts and checksums. [License](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)

## Documentation

| Task | Guides |
| --- | --- |
| Try Skill Engine or move an installation | [Four-skill demo](examples/demo/README.md) · [Installation, backup and migration](PORTABLE.md) |
| Connect an agent | [Hooks, MCP and proxies](INTEGRATION.md) · [API contract](CONTRACT.md) · [Custom HTTP adapter](examples/custom_agent/README.md) · [Cooperative selection](examples/custom_agent/COOPERATIVE.md) |
| Manage a skill library | [Sources and variants](SOURCES.md) · [Updates and recovery](UPDATES.md) · [Read-only governance](GOVERNANCE.md) · [Compositions pilot](COMPOSITION.md) |
| Trace a decision or measure context | [Shared runtime](RUNTIME.md) · [Section reads](SEGMENTS.md) · [Usage and receipts](USAGE.md) · [Feedback and recommendations](OBSERVABILITY.md) |
| Check routing quality | [Evaluation methods](QUALITY.md) · [Frozen results](QUALITY_RESULTS.md) · [Report regression tests](tests/fixtures/README.md) |
| Review a release | [Security and privacy](SECURITY.md) · [Build and verification](RELEASE.md) · [Third-party notices](THIRD_PARTY_NOTICES.md) |
