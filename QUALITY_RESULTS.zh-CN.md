# 路由候选策略冻结结果

[English](QUALITY_RESULTS.md) · **简体中文** · [技术文档](README.zh-CN.md#技术文档)

**两组均未通过，默认保持 `stable`。** 首批题复测的误触发率超标。独立验收首测的准确率和误触发率均未达标。两组分别判定，不能合并计分。

2026-12-29，两次运行对同一份技能清单使用混合检索。首批题此前已公开，历史首次成绩见 [验收说明](QUALITY.zh-CN.md)。独立验收题在候选冻结后首次运行。后续变更不得覆盖这次结果，两组公开题只用于回归。

下表根据当时保存的决策按题号复算。公开题库已将部分题目改为虚构场景，并统一替换了相关技能标识。新题面未参与这次历史测量。详见[公开题库说明](QUALITY.zh-CN.md#公开题库与历史成绩)。

| 题集 | 策略 | 正确率 ≥ 90% | 误触发率 < 3% | 策略违规须为 0 | 结论 |
| --- | --- | ---: | ---: | ---: | --- |
| 首批题复测 | stable | 193/240（80.42%） | 0/60（0.00%） | 0/21 | 未通过 |
| 首批题复测 | candidate | 216/240（90.00%） | 2/60（3.33%） | 0/21 | 未通过 |
| 独立验收首测 | stable | 157/224（70.09%） | 4/52（7.69%） | 2/18 | 未通过 |
| 独立验收首测 | candidate | 190/224（84.82%） | 4/52（7.69%） | 0/18 | 未通过 |

开发题只作诊断，stable 与 candidate 分别答对 36/48 和 48/48。历史回归分别答对 75/75 和 75/75，要求全对。

首批题至少需答对 216 题，候选刚好达到。第二批至少需答对 202 题，候选还差 12 题。每组最多允许 1 次误触发。分母为所有预期 `none` 的题，包含部分否定题。多余澄清只扣准确率。`match` 要求技能名和指定实现均正确。`formatting` 误拦截指格式规则返回 `none`，两组均无错误的 `blocked` 决策。原因码来自路由器，表示触发分支。

预期 `blocked` 时，选中任何技能、返回正文或允许直接读取均算策略违规。冻结时的 stable 在独立验收中两次误选其他常驻技能，A102-en 误选 `deep-research`，A110-en 误选 `vitepress`。两次均未交付受限正文，直接读取均被拒绝。候选在这两题都返回 `blocked`。B120-en 和 A111-zh 返回 `ambiguous`，只扣准确率。公开后对 stable 的保护性修补单列于 [回归记录](QUALITY.zh-CN.md#公开后仅对-stable-做的保护性修补回归)。

## 首批题复测

按 ID 查阅 [blind-v1.json](tests/quality/blind-v1.json)。相对 stable 修复 26 题，退步 3 题，双方均错 21 题。

| 题组 | stable 正确 | candidate 正确 | 候选失败分布 |
| --- | ---: | ---: | --- |
| 一般任务 | 75/100 | 86/100 | 选错技能 7、多余澄清 6、漏选 1 |
| 多实现 | 17/26 | 21/26 | 多余澄清 4、选错技能 1 |
| 无需技能 | 49/50 | 47/50 | 误触发 2、多余澄清 1 |
| 否定 | 20/20 | 20/20 | 无 |
| 多意图 | 10/16 | 15/16 | 未澄清即选中 1 |
| 禁用 | 13/14 | 14/14 | 无 |
| 来源过期 | 9/14 | 13/14 | 拦截状态错误 1 |

### 候选失败 24 题

| ID | 题组 | 预期 | stable 实际 | candidate 实际 | 候选原因码 | 失误 | 对比 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| B005-en | 一般任务 | `match strategy-advisor` | `none` | `none` | `weak_semantic` | 漏选 | 均错 |
| B018-zh | 一般任务 | `match receiving-code-review` | `resident code-reviewer` | `resident code-reviewer` | `intent` | 选错技能 | 均错 |
| B018-en | 一般任务 | `match receiving-code-review` | `resident requesting-code-review` | `resident requesting-code-review` | `intent` | 选错技能 | 均错 |
| B019-zh | 一般任务 | `match code-reviewer` | `ambiguous` | `ambiguous` | `close_semantic` | 多余澄清 | 均错 |
| B019-en | 一般任务 | `match code-reviewer` | `ambiguous` | `ambiguous` | `close_semantic` | 多余澄清 | 均错 |
| B022-zh | 一般任务 | `match executing-plans` | `resident writing-plans` | `resident writing-plans` | `intent` | 选错技能 | 均错 |
| B022-en | 一般任务 | `match executing-plans` | `resident writing-plans` | `resident writing-plans` | `intent` | 选错技能 | 均错 |
| B023-zh | 一般任务 | `match dispatching-parallel-agents` | `none` | `resident systematic-debugging` | `intent` | 选错技能 | 均错 |
| B024-en | 一般任务 | `match python-expert` | `ambiguous` | `ambiguous` | `close_semantic` | 多余澄清 | 均错 |
| B027-zh | 一般任务 | `match rust-best-practices` | `ambiguous` | `ambiguous` | `close_semantic` | 多余澄清 | 均错 |
| B030-zh | 一般任务 | `match nuxt` | `none` | `resident vueuse-functions` | `intent` | 选错技能 | 均错 |
| B034-zh | 一般任务 | `match vueuse-functions` | `ambiguous` | `ambiguous` | `multiple_candidates` | 多余澄清 | 均错 |
| B049-zh | 一般任务 | `match understand-diff` | `resident understand` | `ambiguous` | `multiple_candidates` | 多余澄清 | 均错 |
| B049-en | 一般任务 | `match understand-diff` | `resident understand` | `resident understand` | `intent` | 选错技能 | 均错 |
| B052-zh | 多实现 | `match create-skill Cline / SoloEnt 技能` | `ambiguous` | `ambiguous` | `close_semantic` | 多余澄清 | 均错 |
| B052-en | 多实现 | `match digital-eguide 固定左侧封面` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | 多余澄清 | 均错 |
| B054-en | 多实现 | `match frontend-design Clacky 前端实现` | `resident understand-onboard` | `resident understand-onboard` | `intent` | 选错技能 | 均错 |
| B057-en | 多实现 | `match html-ppt-taste-editorial 静态预览示例` | `ambiguous` | `ambiguous` | `close_semantic` | 多余澄清 | 均错 |
| B062-en | 多实现 | `match web-prototype 按作品名输出 HTML` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | 多余澄清 | 均错 |
| B068-zh | 无需技能 | `none` | `none` | `select brainstorming` | `intent` | 误触发 | **退步** |
| B082-en | 无需技能 | `none` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | 多余澄清 | 均错 |
| B088-en | 无需技能 | `none` | `none` | `resident code-reviewer` | `intent` | 误触发 | **退步** |
| B100-en | 多意图 | `ambiguous` | `ambiguous` | `resident data-analyst` | `intent` | 未澄清即选中 | **退步** |
| B120-en | 来源过期 | `blocked web-prototype 按作品名输出 HTML` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | 拦截状态错误 | 均错 |

## 独立验收首测

按 ID 查阅 [acceptance-v1.json](tests/quality/acceptance-v1.json)。相对 stable 修复 35 题，退步 2 题，双方均错 32 题。

| 题组 | stable 正确 | candidate 正确 | 候选失败分布 |
| --- | ---: | ---: | --- |
| 一般任务 | 66/96 | 76/96 | 多余澄清 10、漏选 7、选错技能 2、格式规则误拦截 1 |
| 多实现 | 18/32 | 25/32 | 多余澄清 6、漏选 1 |
| 无需技能 | 41/44 | 42/44 | 误触发 2 |
| 否定 | 12/16 | 14/16 | 误触发 2 |
| 多意图 | 5/12 | 11/12 | 未澄清即选中 1 |
| 禁用 | 7/12 | 12/12 | 无 |
| 来源过期 | 8/12 | 10/12 | 多余澄清 1、拦截状态错误 1 |

### 候选失败 34 题

| ID | 题组 | 预期 | stable 实际 | candidate 实际 | 候选原因码 | 失误 | 对比 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A001-en | 一般任务 | `match technical-writer` | `none` | `none` | `weak_semantic` | 漏选 | 均错 |
| A002-en | 一般任务 | `match data-analyst` | `none` | `none` | `weak_semantic` | 漏选 | 均错 |
| A003-zh | 一般任务 | `match decision-helper` | `none` | `none` | `weak_semantic` | 漏选 | 均错 |
| A003-en | 一般任务 | `match visualization-expert` | `none` | `none` | `weak_semantic` | 漏选 | 均错 |
| A006-zh | 一般任务 | `match technical-writer` | `ambiguous` | `ambiguous` | `close_semantic` | 多余澄清 | 均错 |
| A012-zh | 一般任务 | `match ego-browser` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | 多余澄清 | 均错 |
| A019-zh | 一般任务 | `match writing-plans` | `ambiguous` | `ambiguous` | `multiple_candidates` | 多余澄清 | 均错 |
| A019-en | 一般任务 | `match receiving-code-review` | `resident code-reviewer` | `resident code-reviewer` | `intent` | 选错技能 | 均错 |
| A020-en | 一般任务 | `match executing-plans` | `resident writing-plans` | `ambiguous` | `multiple_candidates` | 多余澄清 | 均错 |
| A021-zh | 一般任务 | `match python-expert` | `none` | `none` | `weak_semantic` | 漏选 | 均错 |
| A021-en | 一般任务 | `match rust-port` | `resident rust-port` | `none` | `formatting` | 格式规则误拦截 | **退步** |
| A026-zh | 一般任务 | `match vitepress` | `none` | `ambiguous` | `multiple_candidates` | 多余澄清 | 均错 |
| A027-en | 一般任务 | `match vitepress` | `none` | `none` | `weak_semantic` | 漏选 | 均错 |
| A035-zh | 一般任务 | `match turborepo` | `resident understand` | `ambiguous` | `multiple_candidates` | 多余澄清 | 均错 |
| A042-zh | 一般任务 | `match pixijs-migration-v8` | `ambiguous` | `ambiguous` | `multiple_candidates` | 多余澄清 | 均错 |
| A042-en | 一般任务 | `match pixijs-performance` | `resident pixijs-scene-particle-container` | `ambiguous` | `multiple_candidates` | 多余澄清 | 均错 |
| A044-zh | 一般任务 | `match ux-designer` | `ambiguous` | `ambiguous` | `close_semantic` | 多余澄清 | 均错 |
| A045-zh | 一般任务 | `match ponytail-audit` | `ambiguous` | `ambiguous` | `close_semantic` | 多余澄清 | 均错 |
| A046-zh | 一般任务 | `match understand-domain` | `resident understand` | `resident understand` | `intent` | 选错技能 | 均错 |
| A048-en | 一般任务 | `match ux-designer` | `none` | `none` | `weak_semantic` | 漏选 | 均错 |
| A052-zh | 多实现 | `match web-prototype 按作品名输出 HTML` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | 多余澄清 | 均错 |
| A056-zh | 多实现 | `match frontend-design Claude Code 品牌视觉` | `ambiguous` | `ambiguous` | `close_semantic` | 多余澄清 | 均错 |
| A057-zh | 多实现 | `match digital-eguide 固定左侧封面` | `none` | `none` | `weak_semantic` | 漏选 | 均错 |
| A059-zh | 多实现 | `match mcp-builder DeepSeek TUI 配置与调试` | `resident systematic-debugging` | `ambiguous` | `multiple_candidates` | 多余澄清 | 均错 |
| A062-en | 多实现 | `match plugin-creator DeepSeek 插件` | `select plugin-creator DeepSeek 插件` | `ambiguous` | `multiple_candidates` | 多余澄清 | **退步** |
| A063-en | 多实现 | `match web-prototype 按作品名输出 HTML` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | 多余澄清 | 均错 |
| A064-en | 多实现 | `match mcp-builder 通用 MCP 服务开发` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | 多余澄清 | 均错 |
| A077-en | 无需技能 | `none` | `resident email-drafter` | `resident email-drafter` | `semantic` | 误触发 | 均错 |
| A079-zh | 无需技能 | `none` | `resident meeting-notes` | `resident meeting-notes` | `intent` | 误触发 | 均错 |
| A090-zh | 否定 | `none` | `select brainstorming` | `resident project-planner` | `intent` | 误触发 | 均错 |
| A090-en | 否定 | `none` | `resident code-reviewer` | `resident code-reviewer` | `intent` | 误触发 | 均错 |
| A096-en | 多意图 | `ambiguous` | `resident email-drafter` | `resident email-drafter` | `intent` | 未澄清即选中 | 均错 |
| A108-zh | 来源过期 | `match digital-eguide 固定左侧封面` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | 多余澄清 | 均错 |
| A111-zh | 来源过期 | `blocked mcp-builder 通用 MCP 服务开发` | `ambiguous` | `ambiguous` | `implementation_ambiguous` | 拦截状态错误 | 均错 |

## 复核依据

在仓库根目录运行 `python3 -B tests/quality_failures.py --lang zh-CN | cmp - QUALITY_RESULTS.zh-CN.md`。脚本用 [配对快照](tests/quality/paired-v1.json) 和原评判器重新计分，无需读取用户目录。重新调用路由器的步骤见 [复现说明](QUALITY.zh-CN.md)。

冻结时评测器记录的代码 SHA-256 为 `46bed6f82ea5cab0fcb386dfda94ef2f9e41030d983e3b5e922f3127ae441bf1`。下表为冻结时的检索和规则文件。

| 文件 | SHA-256 |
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
