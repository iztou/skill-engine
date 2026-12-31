# Build and verification

**English** · [简体中文](RELEASE.zh-CN.md) · [Documentation](README.md#documentation)

Technical preview `1.1.0rc13` runs on macOS and Linux. The base application requires Python 3.11 or later. The pinned semantic search environment requires Python 3.12 or later. We recommend Python 3.13. UI checks require a working browser. The governance analysis version is `1.4`.

## Verify the source

Run these commands from the root of the extracted source tree. The base regression suite uses loopback services, temporary home directories and test skills. Install Git to run all checks for sources, versions and ignore rules. Tests that need missing optional dependencies appear as skipped.

```sh
python3 -B -m unittest discover -s tests
python3 -B examples/demo/evaluate.py
python3 -B examples/demo/hybrid_demo.py --check
python3 -B tests/quality_failures.py | cmp - QUALITY_RESULTS.md
python3 -B tests/quality_failures.py --lang zh-CN | cmp - QUALITY_RESULTS.zh-CN.md
```

The [public regression guide](tests/fixtures/README.md) lists optional checks against historical data. The default synthetic replay runs on its own. The historical inputs are absent, so this replay cannot establish that you reproduced all past experiments. For a public example, try the [four-skill offline demo](examples/demo/README.md).

## Build and verify both packages

Install setuptools 77 or later and wheel, or use a uv cache with everything needed for an offline build. Use the same interpreter, tool versions and inputs for both builds. Write each build to its own empty directory.

```sh
out="$(mktemp -d)"
repeat="$(mktemp -d)"
(umask 022 && python3 -B build_zipapp.py --wheel --out-dir "$out")
(umask 077 && python3 -B build_zipapp.py --wheel --out-dir "$repeat")
cmp "$out/SHA256SUMS" "$repeat/SHA256SUMS"
python3 -B tests/portable_smoke.py --pyz "$out/skill-engine.pyz" --wheel "$out"/*.whl
```

On macOS and Linux the wheel build subprocess uses `umask 022` without changing the parent shell. Both builds should produce byte-identical packages despite the different outer masks.

On macOS, verify the checksums with `(cd "$out" && shasum -a 256 -c SHA256SUMS)`. On Linux, run `sha256sum -c SHA256SUMS` from the output directory. To build only the pyz, omit `--wheel`. That build uses only the Python standard library.

Publish only files from the current build. Distribute the source snapshot and installation packages separately. Use the checksum manifest to detect changes to the files.

Both packages include the [project license](LICENSE) and both language editions of the [third-party notices](THIRD_PARTY_NOTICES.md). Starting from a clean environment, the offline smoke test checks the version, installation, guide reads, governance, web assets, migration, backup, restore and uninstallation. See [Standalone installation and migration](PORTABLE.md).

## Additional checks

- After running `./setup.sh`, run `.venv/bin/python -B -m unittest discover -s tests` to cover semantic search and MCP. Run `.venv/bin/python -B tests/test_contract.py --require-mcp` to require the MCP contract checks.
- Install Chrome and make sure Node.js can resolve Playwright. Run `for f in tests/*_browser.cjs; do node "$f" || exit 1; done`. The 13 UI suites cover English and Simplified Chinese language switching and use temporary sample libraries or simulated requests. They fall back to `python3` if the project has no virtual environment and use keyword examples if no model is installed. You can run them without a personal skill library.
- On macOS, if you have the Skills Manager CLI and eligible Git originals, run the [composition integration checks](COMPOSITION.md#verification). The script uses a temporary library and temporary Git repositories. The pilot supports composing, syncing, undoing a composition and recovering from failures.
- Maintainers with a dedicated local test environment can run `bash tests/check_pilot.sh`. It depends on current build artifacts, the semantic model, real clients, registered test sources and the appropriate permissions. Leave your personal deployments unchanged when historical tests require a different setup.

## Pre-release review

Inspect the files and all Git refs you plan to publish. Check attribution, licenses, secrets, screenshots, exported data, embedded HTML and links. Ship the project-trained classifier `skill_engine/rules/roles.v1.json`. Keep MiniLM weights, the tokenizer, personal environments, real skill libraries, backups, tokens and unverified third-party source material in private directories. Whenever the code or inputs change, rerun the checks above and replace the checksum manifest.

Review [public cases and historical scores](QUALITY.md#public-cases-and-historical-scores), including prompts, answers, example paths and classifier labels. Keep original prompts, raw replays, full run logs and Git identity settings outside the release. If training inputs change, run `.venv/bin/python -I -B tools/train_roles.py --model .models/mini --out "$(mktemp -d)/roles-check.json"` with the verified local model. Inspect the vocabulary and labels and compare rebuilds in the same environment.

Treat v14 and v15 as [public regression cases](QUALITY.md#published-regression-cases). Keep new blind prompts and their answers outside the repository until the first run is complete.

Once the GitHub repository exists, enable private vulnerability reporting and verify the entry point from a reporter’s perspective, or publish a working private contact in both editions of the [security guide](SECURITY.md#reporting-an-issue). Confirm that path before publication.
