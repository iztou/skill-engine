# Offline demo with four skills

**English** · [简体中文](README.zh-CN.md) · [Documentation](../../README.md#documentation)

Run these commands from the project root with Python 3.11 or later. The demo installs into a temporary directory and reads the bundled skills directly from the repository. You can run it without Skills Manager or a model download.

```sh
SE_HOME="$(mktemp -d)/engine"
./setup.sh --standalone --home "$SE_HOME" --library "$PWD/examples/demo/skills"
python3 "$SE_HOME/skill-engine.pyz" doctor
python3 "$SE_HOME/skill-engine.pyz" route release-notes --read
python3 "$SE_HOME/skill-engine.pyz" governance
```

The router finds an exact match for [release-notes](skills/release-notes/SKILL.md) and returns its guide. The caller uses that guidance to write the release notes.

## Interpreting governance recommendations

Four skills yield six pairs to compare. With the default keyword analysis, look for these two kinds of references.

| From | To | What to check |
|---|---|---|
| [release-notes](skills/release-notes/SKILL.md) | [upgrade-guide](skills/upgrade-guide/SKILL.md) | Breaking changes require migration steps, so the report recommends keeping the upgrade guide. The release notes guide also links to a [checklist](skills/release-notes/references/checklist.md). |
| [change-review](skills/change-review/SKILL.md) | [bug-report](skills/bug-report/SKILL.md) | This reference is optional. Use it when you need to organize evidence for reproducing a bug. |

To open the console, run the next command in the same terminal. The console opens in English. Use the language menu in the upper right to switch to **简体中文** (Simplified Chinese). Press Ctrl+C to stop the service.

```sh
python3 "$SE_HOME/skill-engine.pyz" console --governance-only --open
```

To try **Routing Debugger**, rerun the command without `--governance-only`. Enter the following sample prompt to see how the candidates rank.

> Write release notes for the new Markdown export feature. Explain who benefits and how to upgrade.

The installation points to the original demo directory. To edit the examples, first copy `examples/demo/skills` to a temporary directory and point `--library` at the copy. Keep the console link private because it contains access credentials. Check exported reports for local paths before sharing them.

## Offline evaluation and hybrid sessions

Run each example from the project root. Each creates its own temporary workspace and removes it on exit.

```sh
python3 -B examples/demo/evaluate.py
python3 -B examples/demo/hybrid_demo.py
```

The [offline evaluation](../../QUALITY.md#run-the-offline-demo) checks four matches and two cases that need no skill. The second command prints the publication rule from `release-notes` and a private console link. Follow [Hybrid Routing and Task Evaluation](../../RUNTIME.md#try-hybrid-routing-and-task-evaluation) to check the read and save a review. Press Ctrl+C to stop. Append `--check` to the second command to verify the read without opening a console.
