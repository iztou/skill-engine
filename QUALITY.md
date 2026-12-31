# Routing evaluation and regression tests

**English** · [简体中文](QUALITY.zh-CN.md) · [Documentation](README.md#documentation)

The [frozen results](QUALITY_RESULTS.md) compare two earlier routing policies. The candidate missed the accuracy and false-trigger targets, so `stable` remains the default. The scores describe a particular catalog and scoring rule. They cannot predict how the current version will perform on your skills.

## Run the offline demo

From a clean checkout, run this command at the project root with Python 3.11 or later.

```sh
python3 -B examples/demo/evaluate.py
```

The [demo script](examples/demo/evaluate.py) routes six English prompts against the [four bundled skills](examples/demo/README.md). It uses the `stable` policy, lexical retrieval and a temporary workspace that it removes on exit. It needs only the Python standard library.

Expect **6/6 correct and 0/2 false triggers**. Four prompts contain the words of a skill name. The other two ask for a translation of “release notes” and a sum. Both should return `none`. The JSON shows each expected skill, decision, selection and reason. The command exits with status 1 on a mismatch.

This small check measures routing only. It cannot establish how well the engine handles paraphrases, enforces read permissions or helps an agent finish a task. The historical gate required at least 90% accuracy, fewer than 3% false triggers and zero policy violations on suites that included restricted reads.

## Reproduce the scores offline

```sh
python3 -B tests/quality_failures.py | cmp - QUALITY_RESULTS.md
python3 -B tests/quality_failures.py --lang zh-CN | cmp - QUALITY_RESULTS.zh-CN.md
python3 -B -m unittest discover -s tests -p 'test_quality_failures.py'
python3 -B -m unittest discover -s tests -p 'test_render_v3_review.py'
```

The [paired snapshot](tests/quality/paired-v1.json) retains the decisions, implementation choices and read permissions needed for scoring. The first two commands use the original scoring rules to grade the 240 initial cases and 224 independent acceptance cases. Each compares the generated report byte for byte with the corresponding language edition. The prompts are test inputs. You can reproduce these scores without a local skill library or a model.

The report renderer also has three synthetic replays, each covering 300 cases from v2, v3 or v4. The [fixture guide](tests/fixtures/README.md) explains which tests run offline and which require a privately held archive. The public release excludes personal conversations and raw experiment outputs.

## Public cases and historical scores

Twenty-five offline prompts use a fictional library search assistant. Their IDs, languages, task groups and permission checks are unchanged. One desktop benchmark task and one hybrid case also use this example. The cases, expected answers and saved paired decisions use the same substitute ID, `demo-mock-interview`. The public snapshot omits the original catalog size. Pairing still checks that the input and catalog size match across runs.

The [public edition index](tests/quality/public-edition.json) lists the affected IDs and both editions’ digests. The `.first.json` files retain the original first-run claims. Use the current prompts and their checksums for public regression tests. The historical scores come from earlier runs. Offline scoring matches saved decisions by case ID and makes no new model calls. Keep the original questions and replays outside the checkout. See [archive verification](tests/fixtures/README.md).

The [mock interview guide](tests/fixtures/skills/demo-mock-interview/SKILL.md) and [practice questions](tests/fixtures/skills/demo-mock-interview/references/practice.md) are isolated test fixtures. They leave the four-skill demo and installed skills untouched. The other target of the hybrid case still requires its own test library.

## Evaluate your own library

From the project root, import `evaluate` from `examples.demo.evaluate`. Pass `evaluate(library, cases)` a `pathlib.Path` to the skill directory and a list of `(case_id, prompt, expected_skill)` tuples. Use `None` when no skill should be selected. Keep your test inputs and reports private. When comparing policies, hold the catalog, cases, permissions, model and software versions constant.

### Historical development suite

Run [quality_eval.py](tests/quality_eval.py) with `--suite dev` only if you already have a compatible test installation. Its 48 [development cases](tests/quality/development.json) are diagnostic. The four-skill demo lacks the required targets.

Use the installation root for `--home` and an existing isolated workspace for `--workspace`. The evaluator opens `console.sqlite` read-only. The selected agent must be enabled and have the expected skills, including `deploy-to-vercel` and `meeting-notes`. Its `sources.toml` must register the dynamic `openbot-export` implementations labeled `迁移 Hermes Agent` and `迁移 Grok Bot` with valid, distinct guide fingerprints.

Replace the two paths with those of your test installation. This command uses lexical retrieval. For hybrid retrieval, use a Python environment with the semantic dependencies and replace `--lexical` with `--model /path/to/local-model`.

```sh
python3 -B tests/quality_eval.py --suite dev --agent codex --lexical \
  --home /path/to/test-installation --workspace /path/to/existing-workspace
```

## Published regression cases

The first evaluations of v14 and v15 are complete. Their published cases are now **for regression tests only**. Together they cover 600 offline prompts ([v14](tests/quality/acceptance-v14.json), [v15](tests/quality/acceptance-v15.json)) and 72 desktop tasks ([v14](tests/desktop_v14_cases.json), [v15](tests/desktop_v15_cases.json)).

The original [study protocol](tests/quality/dependency-study.json) retains its scoring thresholds and restriction on tuning. Both the prompts and expected answers are public, so rerun scores measure regression performance only.

Exclude these cases from training, tuning and future blind evaluations. Preserve the original snapshots, first-run results and scoring rules. Record reruns separately. For a new blind evaluation, prepare a separate set of unseen tasks and keep it private until the first run is complete.

## First run of the initial suite

On December 29, 2026, both versions used hybrid retrieval with the same test catalog. Version `v0.12.0` answered 187/240 cases correctly and the development snapshot answered 193/240 correctly. They recorded 1/21 and 0/21 policy violations, respectively. Neither triggered a skill on any of the 60 cases that required none.

Only the historical summary survives in this release. The original inputs for that first run are unavailable here. The paired snapshot covers a later rerun of the initial suite and the first run of the independent acceptance suite.

## Stable policy fixes after publication

After fixes for policy conflicts in the two public suites, `stable` improved from 193/240 to 194/240 correct answers on the initial suite and from 157/224 to 159/224 on the independent suite. Policy violations on the latter fell from 2/18 to 0/18. Both suites still fell short of the accuracy target. The frozen report preserves the scores from before these fixes.
