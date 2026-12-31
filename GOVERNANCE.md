# Skill Governance and read-only analysis

**English** · [简体中文](GOVERNANCE.zh-CN.md) · [Documentation](README.md#documentation)

Start with the [four-skill offline demo](examples/demo/README.md). If you installed the app, run `python3 "$SE_APP" console --governance-only --open` to view the report. If you already have a Skills Manager library, you can also run `python3 -B -m skill_engine console --governance-only --open` from the source directory. Both read-only entry points work without a model download.

The analysis covers the skill inventory introduced in 1.2, upstream tracking in 1.3, and dependencies and cleanup recommendations in 1.4. Reports carry `analysis_version=1.4` and `schema=1`. These numbers refer only to the analysis format. Use `--version` to check the application version.

## Usage

These commands run from the source tree. First prepare a virtual environment using the [setup instructions](README.md#optional-semantic-search). The default library lives in your home directory. To analyze a standalone installation, specify its installation root explicitly.

```sh
# Analyze the current Skills Manager library locally and write JSON to stdout.
./engine governance

# Use verified local MiniLM files. The workspace supplies only an existing event database.
./engine governance --model .models/mini --workspace .console

# Select another central library or a standalone installation root set up with install.
./engine governance --home /path/to/installation

# Open a backup read-only. The current user's installation records are excluded by default.
./engine console --governance-snapshot /path/to/backup --open

# Include separate source evidence. Online verification still requires confirmation.
./engine console --governance-snapshot /path/to/backup --governance-evidence-home "$HOME" --open

# Optionally verify online. Save privately and review excerpts and local paths before sharing.
private_dir="$(mktemp -d)"
./engine governance --snapshot /path/to/backup --evidence-home "$HOME" --online --model .models/mini > "$private_dir/review.json"

# Work offline with a trusted Git clone's committed tree, ignoring uncommitted changes.
./engine governance --snapshot /path/to/backup --lock /path/to/skills-lock.json \
  --repo owner/repository=/path/to/clone --instructions /path/to/AGENTS.md
```

Without a local model or project virtual environment, use `python3 -B -m skill_engine governance` or `python3 -B -m skill_engine console --governance-only`. An installed standalone package defaults to its own library. Selecting a standalone installation with `--home` includes existing usage statistics from its configured workspace. Use `--workspace` to select another source of statistics. Governance never creates or upgrades a database. The regular CLI uses files, lexical matches, structure and rules by default, with no model download. Semantic mode sends only descriptions or short summaries to the local model and keeps vectors in memory.

**Input boundaries**

- `--snapshot` must point to a backup containing `skills-manager.db` and `skills/`. The scan uses only the directory name from each registered path. It never fills gaps from the live library or reads the backup’s operation history. Without evidence of links and settings at the time of the backup, Codex status is unknown and deployments appear as **Registered only**. You cannot combine a backup with `--workspace` or `--project`.
- A live library scan checks registered deployments, symlinks, copied directories, shared paths, name conflicts, Codex entries and disabled settings. A shared directory indicates only that another host might see it. Verified application adapters appear separately under `applications` and are excluded from central library totals. Other hosts’ internal settings may be inaccessible.
- For a live Skills Manager library, the scan checks the user’s installation lockfile, known plugin repositories and `AGENTS.md` by default. Standalone directories and backups require `--evidence-home` to include this additional evidence. You can repeat `--lock`, `--instructions` and `--repo`. The CLI includes a project directory only when you supply `--project`.
- Local review runs offline by default. The `--online` option contacts only GitHub repositories from candidates and historical mappings, revealing the repositories and revisions being checked. Adding `--search-github` also submits the names of up to five unresolved imports to public repository search. Results are limited to public repositories with the same name and cannot establish the original installation source. The console keeps name searches disabled.
- The regular console keeps its existing workspace. The dedicated read-only console skips workspace initialization and agent registration and exposes no APIs for changes. Background jobs run one at a time in memory. Browser requests can choose whether to go online but cannot specify scan paths. Analysis never invokes Skills Manager write commands, runs skill scripts or changes Git clones. SQLite reads use private temporary copies and check the write-ahead log (WAL). Online checks use disposable bare clones and clean them up on normal completion.
- The full JSON report is for local review. It contains paths, deployments, tags, descriptions, headings and short rule excerpts. Redact sensitive details before sharing. The report excludes full guides, personal note text, command history and Git credentials.

## Read the report

Open **Review together** to start with priority pairs. Select a skill name to check its source, impact, unique sections and supporting files. Use **Focus areas** to filter for dependency risks, standalone display commands and new host requirements introduced by updates.

| Report field | Meaning |
|---|---|
| `summary.total / git / deployments / paths` | Counts of central registrations, Git bindings, logical deployments and distinct registered paths |
| `matrix` | Groups by registered tool identifier, with skill IDs, path counts and a breakdown of observed states |
| `skills[].candidates` | Source evidence from existing bindings, installation lockfiles, sync files, plugin repositories, documentation and other sources |
| `skills[].upstream` | Repository, subpath, commit, evidence, history and file differences checked in this run. Existing binding fields retain their original meaning |
| `skills[].requires / required_by / instructed` | Static references, callers with hard dependencies and protection from instructions. Optional references do not automatically protect the referenced skill |
| `skills[].usage` | Existing selections and feedback for ordinary requests, grouped by name. Excludes debug, test and unconfirmed traffic. Native calls by other hosts are outside the scan |
| `skills[].advice` | `action` identifies the current priority and `retention` assesses whether to keep the local copy. You can restore the source and keep the original at the same time |
| `skills[].advice.assessment` | `intent` identifies the option under review. `why`, `successor` and `losses` explain the reasoning, what could take over and what could be lost |
| `summary.simplification` | Counts of skills under cleanup review, options by type, assets needing review and potential replacements by status. Excludes ignored recommendations |
| `relations[]` | Skill pairs with a detected relationship. Other readable pairs count as having no detected link. That result cannot establish independence |

**Sources.** Known Git bindings take priority. The scan checks installation records and the validity of the current address separately. Once declarations match, it compares the main guide, supporting files and executable bits. Public repository lookups and matching directory names establish candidates only. When several entries share a name, the scan checks whether exactly one directory ever contained the local version. Any remaining ambiguity stays flagged as a conflict. A move requires evidence of an addition in the same commit, identical Git objects or a historical mirror mapping. A merge requires deletion of the old file, addition of material on the topic and a reference from the current main guide. A missing path, truncated history, network failure or lack of access alone cannot establish that a skill is obsolete.

**Relationships.** The scan gathers separate evidence from full directory fingerprints, main guides, word pairs and sections, semantic similarity, division of responsibilities, and conflicts in tools or conditions. Coverage measures how much of each guide’s adjacent word pairs the two guides share. This percentage measures text overlap only. One-way coverage requires the entire guide body to appear in the other guide, with no supporting files unique to the covered skill. Similarity is used only to find candidates. `review_together` includes complementary and conflicting pairs. `combination` has stricter criteria. Neither creates a skill.

**Recommendations.** Scripts, rules, references, user instructions, presets, notes and important feedback can affect the result. After an upstream merge, the report can recommend moving a whole group to a successor only if all callers belong to the same batch. Unknown deployment status prevents the report from confirming readiness. Unverified user entry points, conflicting names, an external app taking over or incomplete fingerprints limit removal recommendations. Archiving, simplifying static displays and sharing an entry point all require human confirmation. Missing usage records do not establish inactivity. Analysis does not assess whether a model could handle the task on its own.

**Preferences.** On the details page, mark a skill as kept or ignore the recommendation. By default, choices live only in the current page’s memory. Export them to import later, or use `--preferences preferences.json` to load the same format in the CLI. Under `decisions` in `{"schema":1,"decisions":{}}`, use skill IDs as keys. Each entry contains a `value` of `keep` or `ignore` and the full content fingerprint in `hash`. The scan skips old choices after content changes and keeps the original evidence intact.

## Three questions for cleanup recommendations

Select an item in **Cleanup candidates**. The five cleanup options are to move work to a parent skill, archive a skill, remove an identical copy, share an entry point or offer a quick reference. Counts are per skill. If two skills each suggest sharing an entry with the other, both appear as separate rows. **Review assets first** narrows the list to items whose local materials need checking.

**Why this recommendation?** The `why` field explains the local trade-offs. A skill qualifies for archive review only when upstream has removed it, the historical directory matches the local one and the scan finds no protection conditions. If assets remain, `intent=archive` records that the scan evaluated archiving. The values `action=review` and `retention=review` mean you should check the assets before deciding whether to archive. The report always recommends keeping at least one complete copy of each duplicated package. Analysis never updates, overwrites or deletes skills.

**What could take over?** The `successor.answer` field gives the conclusion. The `targets` field lists skill IDs, names and optional material paths from this scan. Similarity alone cannot establish a successor. The `status` field indicates the strength of the evidence.

| Status | What the evidence establishes |
|---|---|
| `conditional` | The upstream parent skill already references the relevant material. Verify the local version, deployments, calls within the group and any rewritten content |
| `duplicate` | A complete copy with the same fingerprint will remain. Aliases for the original entry may stop working |
| `partial` | Another skill includes the original guide body, or similar tasks share some steps. Use this for comparison only. Full replacement remains unverified |
| `joint` | A shared entry is worth evaluating. Preserve distinct responsibilities, parameters, tools and update sources |
| `none` | No verified replacement exists. Keep the original entry if you still use it |
| `retained` | Keep the original or load it on demand. Nothing takes over |

**What could be lost?** In `losses[]`, `kind` distinguishes risks involving guide text, assets, scripts, migration differences, names, dependencies, deployments and other details. The `path` is relative to the package. The `line` number starts at 1, with 0 indicating no specific line. Each item includes up to three guide excerpts and three asset samples. The scan skips examples, fenced code, potentially sensitive content and multiline fragments that could be misleading out of context. Identical text in both entries is excluded from unique points. The scan compares asset fingerprints first and never executes scripts. This evidence cannot establish equivalent model performance. Check for excerpts from local materials before sharing the report.

For an upstream merge, `upstream.material_transfer` compares Git objects and executable bits. It distinguishes files preserved unchanged, files whose contents changed under the same name, files with no matching name or content, and files that could not be verified. Rewritten or renamed files may still serve the original purpose. If dependencies or user preferences prevent a caller from migrating, the entries it depends on within the group remain protected.

## Limits and verification

An inventory covers up to 4,096 skills or standalone directory entries. Each package is limited to 2,048 entries and 32 MiB. The main guide and `SYNC.md` are each limited to 256 KiB. Links, missing files and exceeded limits mark the inventory entry as incomplete, so it cannot establish that two copies are identical. With more than 512 readable entries, the report explicitly skips exhaustive pairwise comparison. Git verification reuses a snapshot for each repository and branch, with up to 32 repository and branch combinations per batch. Temporary clones go back up to 1,600 commits. The main guide history check examines up to 160 changes for duplicates. Network failures and incomplete history reduce confidence in the results.

```sh
python3 -B -m unittest discover -s tests -p 'test_governance*.py'
python3 -B -m unittest discover -s tests -p test_simplification_review.py
python3 -B -m unittest discover -s tests -p test_console.py -k governance
node tests/governance_browser.cjs
```

The browser tests also require a local Chrome installation and Playwright. Packaging tests run governance after a standalone installation and check that the app ships its web assets. The [three-question verification tool](tools/review_simplification.py) uses frozen output and the original snapshot to verify files, line numbers and successor targets without manual labels. The [historical comparison tool](tools/compare_governance.py) requires your own private snapshots and records from each stage. The public release includes no personal inputs.
