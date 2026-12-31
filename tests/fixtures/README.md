# Offline report regression tests

**English** · [简体中文](README.zh-CN.md) · [Documentation](../../README.md#documentation)

Run this command from the source root. The default checks work without a personal skill library, network access, a model or archived reports.

```sh
python3 -B -m unittest discover -v -s tests -p test_render_v3_review.py
```

The [tests](../test_render_v3_review.py) use 300 cases from each of the v2, v3 and v4 [sanitized regression suites](../quality/). For each suite they construct two **synthetic replays** using the same rules. Each replay misses two single-target cases, with one miss in common. The candidate also misses one target in a two-target case, routes one plain-text prompt to a skill, misroutes one alternative and records one restricted read.

The tests run the actual comparison, diagnostics, loading and rendering code. Each public suite has a neighboring `.sha256` file. The loader checks that digest against the question file and the paired report, then verifies the digest of the parsed cases. The tests also check the counts and the digest of each complete UTF-8 page. The temporary pages test rendering. Their scores do not measure routing quality.

Local pages show a source link only when its fixed relative URL reaches the intended file from the HTML output directory. This also applies to `--out`. The renderer never writes custom input paths into links. The archive comparison keeps the original links to reproduce the saved HTML byte for byte.

When changing the renderer, review the paired results, browser interactions and page differences before updating the expected digests in `PUBLIC_PAGES`. Set `REVIEW_BROWSER=chrome` to include desktop and mobile viewport checks. This requires Chrome and a Playwright installation that Node.js can resolve.

## Two independent historical checks

The default run skips these checks. Keep the original prompts, reports and rendered pages in a private directory outside the repository. Sanitized prompts and synthetic scores cannot reproduce a historical run.

Set `REVIEW_ARCHIVE_ROOT` to that private directory. Under its `quality/` subdirectory, supply the original `acceptance-vN.json` and matching `acceptance-vN.sha256` for each version you verify. The historical checks use the archive for question text. They verify both the file digest and the digest of the parsed cases against the recorded evidence.

- **v3 and v4** require the original `acceptance-first.json` and `index.html` under both `v3/` and `v4/`. The test checks the original `.first.json` claims and compares the regenerated pages byte for byte with the archived pages.
- **v2** also requires `REVIEW_V2_SMOKE` pointing to the original **next/next** paired replay. Two isolated workers ran the same policy on the same library. See `--suite acceptance-v2` in [quality_v3.py](../quality_v3.py) for the file format. If you only have v2, append `-k test_external_v2_smoke` to the test command above.

The v2 check expects 300 cases. Both versions left 75 cases unresolved on the first pass and 85 with replay included. It also expects four misrouted alternatives, zero unauthorized reads and 15 complete two-target cases. The first v2 stable/next run, later public v3 replays and a fresh run today may all produce different numbers. Leave the check skipped if you lack the original.

The separate [v2 report renderer](../render_v2_review.py) needs the original v2 questions and their digest in `quality/` plus `acceptance-first.json`, `legacy-candidate.json`, `desktop-first.json` and `desktop-recheck.json` in `v2/`. It verifies the five original JSON files and writes `v2/index.html` under `REVIEW_ARCHIVE_ROOT`. The [browser check](../review_v2.cjs) uses the same directory.
