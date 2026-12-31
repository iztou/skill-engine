# Standalone installation and migration

**English** · [简体中文](PORTABLE.zh-CN.md) · [Documentation](README.md#documentation)

Use Python 3.11 or later on macOS or Linux. Keyword routing, follow-up section reads, HTTP and the console need only the standard library. You can install Skill Engine without Skills Manager. Installation leaves agent settings untouched and registers no services.

## Getting started

To install from source, run these commands from the project root. Choose a new directory dedicated to this installation. To try the four sample skills first, see [Try it offline](README.md#try-it-offline).

```sh
SE_HOME="$HOME/.local/share/skill-engine"
SE_APP="$SE_HOME/skill-engine.pyz"
SE_WORK="$SE_HOME/workspace"
./setup.sh --standalone --home "$SE_HOME"
python3 "$SE_APP" doctor
python3 "$SE_APP" console --open
```

If you downloaded the single-file release, put it in `dist/` and replace the `./setup.sh` command above with `python3 dist/skill-engine.pyz install --home "$SE_HOME"`. The source tree ships without prebuilt files.

To use an existing directory of skills, pass `--library /absolute/path/to/library` at installation time. To reuse a workspace, pass `--workspace /absolute/path/to/workspace`. Save the actual paths the installer returns for future maintenance. The installer refuses to overwrite an existing app or configuration with the same name.

If you have only the wheel, run these commands in a directory containing only this release's files, or replace the wildcard with the exact path to one wheel. Choose an unused installation directory.

```sh
SE_HOME="$HOME/.local/share/skill-engine"
SE_APP="$SE_HOME/skill-engine.pyz"
SE_WORK="$SE_HOME/workspace"
python3 -m venv .engine-env
.engine-env/bin/python -m pip install --no-index --no-deps ./skill_engine_local-*.whl
.engine-env/bin/skill-engine install --home "$SE_HOME"
```

### Why does a new installation show zero skills?

The default library at `$SE_HOME/skills` starts empty. Give each skill its own directory directly under the library and put its guide in `SKILL.md`. This example writes a guide only if it can create a new directory.

```sh
mkdir "$SE_HOME/skills/local-demo" && printf '%s\n' \
  '---' 'name: local-demo' 'description: Local demo' '---' '# Sample guide' \
  > "$SE_HOME/skills/local-demo/SKILL.md"
python3 "$SE_APP" route local-demo --read
python3 "$SE_APP" route local-demo --segmented
```

The engine checks the library again on the next request. It uses `name` from the front matter, falling back to the directory name. Each guide must be UTF-8 text no larger than 96 KiB. Set `disable-model-invocation: true` to require manual invocation and prevent automatic loading. Conflicting names stay unavailable until you resolve the conflict. The `doctor` command counts damaged, empty or invalid entries under `invalid_entries`. The engine ignores symlinks to other directories when looking for local skills.

In **Skill Sources**, you can register external and project skills separately. For project skills, specify both the project root and the skill directory. Only requests made within that root can match those skills. The installed launcher preserves the caller's working directory. After moving to another machine, check the absolute paths, hosts and capability requirements in each registration.

### Which library and workspace does each launcher use?

| Entry point | Library and workspace |
|---|---|
| Installed `$SE_APP` | Defaults to the adjacent `skill-engine.json`. Passing the same `--home` again preserves the installation’s workspace, including a custom one. Default relative paths move with the installation. |
| Release pyz, wheel CLI, `python3 -m skill_engine` or `./engine` | Defaults to Skills Manager. Pass `--home "$SE_HOME"` to use a standalone installation and its configured workspace. The checkout’s `.console` is a fallback for `./engine console`. |

An explicit `--workspace "$SE_WORK"` takes precedence. When you switch to another installation, its own workspace supplies the policies and route log. With a Skills Manager library, pass `--workspace` to share console policies with routing commands. Governance reads existing statistics only. A backup scan never inherits a live workspace. For maintenance commands, pass the paths shown below.

Check that `doctor` reports `directory` or `manager` for `backend`. Directory mode requires a valid standalone installation marker. A damaged database, invalid marker or overlap between the two sources causes an immediate error. Keep the installation outside any library managed by Skills Manager.

Semantic search requires a separate local model and dependencies. MCP requires its SDK. Running `./setup.sh` from source without arguments uses the network to set up the semantic search environment.

## Backup, restore and migration

Stop processes that write to the workspace before you start, especially before an upgrade. The first two commands back up the workspace and restore it into a new directory. The last two show how to migrate the original workspace directly into a separate new directory and check the result. Save the archive outside the workspace. The commands reject existing output files and destination directories.

```sh
python3 "$SE_APP" backup --workspace "$SE_WORK" --out "$HOME/skill-engine-backup.zip"
python3 "$SE_APP" restore --archive "$HOME/skill-engine-backup.zip" --workspace "$HOME/skill-engine-restored"
python3 "$SE_APP" migrate --workspace "$SE_WORK" --out "$HOME/skill-engine-migrated"
python3 "$SE_APP" doctor --workspace "$HOME/skill-engine-migrated"
```

The backup uses SQLite's online backup API for both databases, including committed records in the write-ahead log (WAL). It also preserves the current and previous source registries, approved guide snapshots and version history.

**Backups are unencrypted.** They may contain guide text, paths, policies and usage records. Store them as private data. Restore only archives from trusted sources. SHA-256 checks can detect content changes but cannot establish who supplied the archive.

The archive excludes the skill library, external source directories, models, generated agent integrations, the application itself and short-term machine counters. Move the library separately when changing machines.

Restoring or migrating clears references to old integrations in the new workspace and leaves running services on their current workspace. The returned `adapters_to_restage` value tells you how many integrations to regenerate in **Agent Setup**. Verify the new directory with `--workspace` before switching to it. On a new machine, you can run `restore` from the release package first, then point `install --workspace` at the restored directory.

Restore accepts only the expected files and requires complete databases and version history. Archives can contain up to 8,192 entries and up to 512 MiB of workspace data. The restore process validates files and migrates databases in a temporary directory. The destination appears only after all checks pass.

## Upgrading and uninstalling

Put the new release in `dist/` and run the upgrade with the **new release package**. The upgrade saves a fresh backup before migrating the workspace and updating the standalone app. Omit `--home` to upgrade only the workspace. If someone has edited the standalone app manually, the upgrade stops and preserves the existing file.

```sh
python3 dist/skill-engine.pyz upgrade --home "$SE_HOME" --workspace "$SE_WORK" --backup "$HOME/skill-engine-before-upgrade.zip"
python3 "$SE_APP" doctor
python3 dist/skill-engine.pyz uninstall --home "$SE_HOME"
```

The last command previews the uninstall. Check its output, then append `--apply` to remove only the installer-managed `skill-engine.pyz` and `skill-engine.json` files. The workspace and library stay in place. If you installed the wheel separately, run `python -m pip uninstall skill-engine-local` in the corresponding virtual environment to remove it.

## Local release checks

```sh
python3 -B -m unittest discover -s tests -p 'test_portab*.py'
out="$(mktemp -d)"
python3 -B build_zipapp.py --wheel --out-dir "$out"
python3 -B tests/portable_smoke.py --pyz "$out/skill-engine.pyz" --wheel "$out"/*.whl
```

Omit `--wheel` to build only the pyz. A full build requires setuptools 77 or later installed locally, or uv with the build dependencies already cached. The only build inputs are package modules, web assets, rules, license files, third-party notices and release metadata. To check reproducibility, use the same toolchain and source to rebuild in a different directory with `--out-dir`, then compare the two `SHA256SUMS` files.

The smoke test uses a temporary `HOME`, a clean virtual environment and a random local port. It checks installation, rule loading, segmented routing, console assets, upgrades, restores, migration and uninstallation.
