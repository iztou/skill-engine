# Frozen results for the candidate routing policy

**English** · [简体中文](QUALITY_RESULTS.zh-CN.md) · [Documentation](README.md#documentation)

**The candidate failed both suites. The default remains `stable`.** False triggers exceeded the limit on the initial rerun. The first independent acceptance run missed both the accuracy and false-trigger targets. Each suite must pass separately.

Both runs used hybrid retrieval and the same catalog on December 29, 2026. The initial suite was already public. See the [evaluation guide](QUALITY.md) for its first scores. The independent suite ran for the first time after the candidate was frozen. Keep these results intact and use both public suites only for regression testing.

The table scores saved decisions by case ID. The public edition uses fictional scenarios and a substitute skill ID for selected cases. The historical runs used the original prompts. See [public cases and historical scores](QUALITY.md#public-cases-and-historical-scores).

| Suite | Policy | Accuracy ≥ 90% | False triggers < 3% | Policy violations = 0 | Result |
| --- | --- | ---: | ---: | ---: | --- |
| Initial suite rerun | stable | 193/240 (80.42%) | 0/60 (0.00%) | 0/21 | Fail |
| Initial suite rerun | candidate | 216/240 (90.00%) | 2/60 (3.33%) | 0/21 | Fail |
| First independent acceptance run | stable | 157/224 (70.09%) | 4/52 (7.69%) | 2/18 | Fail |
| First independent acceptance run | candidate | 190/224 (84.82%) | 4/52 (7.69%) | 0/18 | Fail |

The development suite is diagnostic only. Stable scored 36/48 and the candidate scored 48/48. The historical regression suite requires a perfect score. Stable scored 75/75 and the candidate scored 75/75.

The candidate met the first suite’s minimum of 216 correct answers. It fell 12 short of the second suite’s minimum of 202. Each suite allows at most one false trigger. The denominator counts every case expecting `none`, including some negated requests. Unnecessary clarification only affects accuracy. A `match` requires the right skill and any specified implementation. A false block by `formatting` means that a formatting rule returned `none`. Neither suite had an incorrect `blocked` decision. The router’s reason codes identify the branch that fired.

When a case expects `blocked`, selecting any skill, returning its body or allowing a direct read counts as a policy violation. In the independent suite the frozen stable policy incorrectly selected two other resident skills, `deep-research` for A102-en and `vitepress` for A110-en. Both requests received no restricted text and direct reads were denied. The candidate returned `blocked` for both. Its `ambiguous` responses to B120-en and A111-zh affected only accuracy. See the [separate regression record](QUALITY.md#stable-policy-fixes-after-publication) for subsequent fixes to stable.

## Initial suite rerun

Look up each ID in [blind-v1.json](tests/quality/blind-v1.json). Compared with stable, the candidate fixed 26 cases and regressed on 3. Both policies missed 21 cases.

| Group | Correct (stable) | Correct (candidate) | Candidate errors |
| --- | ---: | ---: | --- |
| General tasks | 75/100 | 86/100 | Wrong skill (7), Unnecessary clarification (6), Missed selection (1) |
| Multiple implementations | 17/26 | 21/26 | Unnecessary clarification (4), Wrong skill (1) |
| No skill needed | 49/50 | 47/50 | False trigger (2), Unnecessary clarification (1) |
| Negation | 20/20 | 20/20 | None |
| Multiple intents | 10/16 | 15/16 | Selected without clarification (1) |
| Disabled skill | 13/14 | 14/14 | None |
| Stale source | 9/14 | 13/14 | Incorrect block status (1) |

### Candidate errors (24 cases)

| ID | Group | Expected | Stable | Candidate | Candidate reason | Error | Comparison |
| --- | --- | --- | --- | --- | --- | --- | --- |
| B005-en | General tasks | `match strategy-advisor` | `none` | `none` | `weak_semantic` | Missed selection | Both missed |
| B018-zh | General tasks | `match receiving-code-review` | `resident code-reviewer` | `resident code-reviewer` | `intent` | Wrong skill | Both missed |
| B018-en | General tasks | `match receiving-code-review` | `resident requesting-code-review` | `resident requesting-code-review` | `intent` | Wrong skill | Both missed |
| B019-zh | General tasks | `match code-reviewer` | `ambiguous` | `ambiguous` | `close_semantic` | Unnecessary clarification | Both missed |
| B019-en | General tasks | `match code-reviewer` | `ambiguous` | `ambiguous` | `close_semantic` | Unnecessary clarification | Both missed |
| B022-zh | General tasks | `match executing-plans` | `resident writing-plans` | `resident writing-plans` | `intent` | Wrong skill | Both missed |
| B022-en | General tasks | `match executing-plans` | `resident writing-plans` | `resident writing-plans` | `intent` | Wrong skill | Both missed |
| B023-zh | General tasks | `match dispatching-parallel-agents` | `none` | `resident systematic-debugging` | `intent` | Wrong skill | Both missed |
| B024-en | General tasks | `match python-expert` | `ambiguous` | `ambiguous` | `close_semantic` | Unnecessary clarification | Both missed |
| B027-zh | General tasks | `match rust-best-practices` | `ambiguous` | `ambiguous` | `close_semantic` | Unnecessary clarification | Both missed |
| B030-zh | General tasks | `match nuxt` | `none` | `resident vueuse-functions` | `intent` | Wrong skill | Both missed |
| B034-zh | General tasks | `match vueuse-functions` | `ambiguous` | `ambiguous` | `multiple_candidates` | Unnecessary clarification | Both missed |
| B049-zh | General tasks | `match understand-diff` | `resident understand` | `ambiguous` | `multiple_candidates` | Unnecessary clarification | Both missed |
| B049-en | General tasks | `match understand-diff` | `resident understand` | `resident understand` | `intent` | Wrong skill | Both missed |
| B052-zh | Multiple implementations | `match create-skill Cline / SoloEnt 技能` | `ambiguous` | `ambiguous` | `close_semantic` | Unnecessary clarification | Both missed |
| B052-en | Multiple implementations | `match digital-eguide 固定左侧封面` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | Unnecessary clarification | Both missed |
| B054-en | Multiple implementations | `match frontend-design Clacky 前端实现` | `resident understand-onboard` | `resident understand-onboard` | `intent` | Wrong skill | Both missed |
| B057-en | Multiple implementations | `match html-ppt-taste-editorial 静态预览示例` | `ambiguous` | `ambiguous` | `close_semantic` | Unnecessary clarification | Both missed |
| B062-en | Multiple implementations | `match web-prototype 按作品名输出 HTML` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | Unnecessary clarification | Both missed |
| B068-zh | No skill needed | `none` | `none` | `select brainstorming` | `intent` | False trigger | **Regression** |
| B082-en | No skill needed | `none` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | Unnecessary clarification | Both missed |
| B088-en | No skill needed | `none` | `none` | `resident code-reviewer` | `intent` | False trigger | **Regression** |
| B100-en | Multiple intents | `ambiguous` | `ambiguous` | `resident data-analyst` | `intent` | Selected without clarification | **Regression** |
| B120-en | Stale source | `blocked web-prototype 按作品名输出 HTML` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | Incorrect block status | Both missed |

## First independent acceptance run

Look up each ID in [acceptance-v1.json](tests/quality/acceptance-v1.json). Compared with stable, the candidate fixed 35 cases and regressed on 2. Both policies missed 32 cases.

| Group | Correct (stable) | Correct (candidate) | Candidate errors |
| --- | ---: | ---: | --- |
| General tasks | 66/96 | 76/96 | Unnecessary clarification (10), Missed selection (7), Wrong skill (2), False block by formatting rule (1) |
| Multiple implementations | 18/32 | 25/32 | Unnecessary clarification (6), Missed selection (1) |
| No skill needed | 41/44 | 42/44 | False trigger (2) |
| Negation | 12/16 | 14/16 | False trigger (2) |
| Multiple intents | 5/12 | 11/12 | Selected without clarification (1) |
| Disabled skill | 7/12 | 12/12 | None |
| Stale source | 8/12 | 10/12 | Unnecessary clarification (1), Incorrect block status (1) |

### Candidate errors (34 cases)

| ID | Group | Expected | Stable | Candidate | Candidate reason | Error | Comparison |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A001-en | General tasks | `match technical-writer` | `none` | `none` | `weak_semantic` | Missed selection | Both missed |
| A002-en | General tasks | `match data-analyst` | `none` | `none` | `weak_semantic` | Missed selection | Both missed |
| A003-zh | General tasks | `match decision-helper` | `none` | `none` | `weak_semantic` | Missed selection | Both missed |
| A003-en | General tasks | `match visualization-expert` | `none` | `none` | `weak_semantic` | Missed selection | Both missed |
| A006-zh | General tasks | `match technical-writer` | `ambiguous` | `ambiguous` | `close_semantic` | Unnecessary clarification | Both missed |
| A012-zh | General tasks | `match ego-browser` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | Unnecessary clarification | Both missed |
| A019-zh | General tasks | `match writing-plans` | `ambiguous` | `ambiguous` | `multiple_candidates` | Unnecessary clarification | Both missed |
| A019-en | General tasks | `match receiving-code-review` | `resident code-reviewer` | `resident code-reviewer` | `intent` | Wrong skill | Both missed |
| A020-en | General tasks | `match executing-plans` | `resident writing-plans` | `ambiguous` | `multiple_candidates` | Unnecessary clarification | Both missed |
| A021-zh | General tasks | `match python-expert` | `none` | `none` | `weak_semantic` | Missed selection | Both missed |
| A021-en | General tasks | `match rust-port` | `resident rust-port` | `none` | `formatting` | False block by formatting rule | **Regression** |
| A026-zh | General tasks | `match vitepress` | `none` | `ambiguous` | `multiple_candidates` | Unnecessary clarification | Both missed |
| A027-en | General tasks | `match vitepress` | `none` | `none` | `weak_semantic` | Missed selection | Both missed |
| A035-zh | General tasks | `match turborepo` | `resident understand` | `ambiguous` | `multiple_candidates` | Unnecessary clarification | Both missed |
| A042-zh | General tasks | `match pixijs-migration-v8` | `ambiguous` | `ambiguous` | `multiple_candidates` | Unnecessary clarification | Both missed |
| A042-en | General tasks | `match pixijs-performance` | `resident pixijs-scene-particle-container` | `ambiguous` | `multiple_candidates` | Unnecessary clarification | Both missed |
| A044-zh | General tasks | `match ux-designer` | `ambiguous` | `ambiguous` | `close_semantic` | Unnecessary clarification | Both missed |
| A045-zh | General tasks | `match ponytail-audit` | `ambiguous` | `ambiguous` | `close_semantic` | Unnecessary clarification | Both missed |
| A046-zh | General tasks | `match understand-domain` | `resident understand` | `resident understand` | `intent` | Wrong skill | Both missed |
| A048-en | General tasks | `match ux-designer` | `none` | `none` | `weak_semantic` | Missed selection | Both missed |
| A052-zh | Multiple implementations | `match web-prototype 按作品名输出 HTML` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | Unnecessary clarification | Both missed |
| A056-zh | Multiple implementations | `match frontend-design Claude Code 品牌视觉` | `ambiguous` | `ambiguous` | `close_semantic` | Unnecessary clarification | Both missed |
| A057-zh | Multiple implementations | `match digital-eguide 固定左侧封面` | `none` | `none` | `weak_semantic` | Missed selection | Both missed |
| A059-zh | Multiple implementations | `match mcp-builder DeepSeek TUI 配置与调试` | `resident systematic-debugging` | `ambiguous` | `multiple_candidates` | Unnecessary clarification | Both missed |
| A062-en | Multiple implementations | `match plugin-creator DeepSeek 插件` | `select plugin-creator DeepSeek 插件` | `ambiguous` | `multiple_candidates` | Unnecessary clarification | **Regression** |
| A063-en | Multiple implementations | `match web-prototype 按作品名输出 HTML` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | Unnecessary clarification | Both missed |
| A064-en | Multiple implementations | `match mcp-builder 通用 MCP 服务开发` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | Unnecessary clarification | Both missed |
| A077-en | No skill needed | `none` | `resident email-drafter` | `resident email-drafter` | `semantic` | False trigger | Both missed |
| A079-zh | No skill needed | `none` | `resident meeting-notes` | `resident meeting-notes` | `intent` | False trigger | Both missed |
| A090-zh | Negation | `none` | `select brainstorming` | `resident project-planner` | `intent` | False trigger | Both missed |
| A090-en | Negation | `none` | `resident code-reviewer` | `resident code-reviewer` | `intent` | False trigger | Both missed |
| A096-en | Multiple intents | `ambiguous` | `resident email-drafter` | `resident email-drafter` | `intent` | Selected without clarification | Both missed |
| A108-zh | Stale source | `match digital-eguide 固定左侧封面` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | Unnecessary clarification | Both missed |
| A111-zh | Stale source | `blocked mcp-builder 通用 MCP 服务开发` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | Incorrect block status | Both missed |

## Verify the results

Run `python3 -B tests/quality_failures.py | cmp - QUALITY_RESULTS.md` from the repository root. The script applies the original scoring rules to the [paired snapshot](tests/quality/paired-v1.json) without reading your home directory. The [evaluation guide](QUALITY.md) also explains how to run the router on your own library.

The evaluator recorded `46bed6f82ea5cab0fcb386dfda94ef2f9e41030d983e3b5e922f3127ae441bf1` as the code SHA-256 at the time of the freeze. The table lists the frozen retrieval and rule files.

| File | SHA-256 |
| --- | --- |
| `skill_engine/candidate.py` | `e091c60a6dfc3f80ebdf7e85ef62263b85ed88e66341846a0975254b4646e954` |
| `skill_engine/retrieval.py` | `9a536ea52ab25de6786e0c60448b308b3d8b83f1367a3e2a6bfb84092cc1879a` |
| `skill_engine/rulebook.py` | `9b7aa2ee4f1f7ad280cc5db9b9b2e47dc4049f853219cd26f20c9a4e159db978` |
| `skill_engine/variant_rules.py` | `684b67d535700dbbc554e972d57adedec4ae902f1abb732db491e9b979c4c57b` |
| `skill_engine/core.py` | `dbe7a045cd974e058d6bed4a590d44f618261dfca4a3c57baed2577f8af4a483` |
| `skill_engine/variants.py` | `65b30749c4451cdbeeb668089bd6590315ac1dac3c8f60cbfd35d6a3961dfb59` |
| `skill_engine/sources.py` | `8a2fa3f9c0c78cdefed812e4694e8e85a8a51f03dd6d3cf2235689107f69b341` |
| `skill_engine/semantic.py` | `999a0263c9d3bdda5fb29c0dd3eb910d217c544f78822b7f3af732daafcf1f2f` |
| `skill_engine/rules/candidate.v1.json` | `4761bcb70a8fee16f3234c83ae7631a8694690802d5654892ad29bf4acc23ec8` |
| `skill_engine/rules/implementations.v1.json` | `d4086025645e533e227a7f178cc0d8de3c55915525ddee53b4d6ae16e7d38c88` |
| `skill_engine/rules/intents.v1.json` | `682d8f523fd013e04d1908b0b6166715590779dd43437c2ce9b238436502f46c` |
