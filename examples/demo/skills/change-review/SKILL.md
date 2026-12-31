---
name: change-review
description: 审查本次变更的行为差异与测试缺口，按影响排序。Review a patch for regressions and missing tests.
---

# 变更审查 / Patch review

只检查给定差异和理解该差异所需的上下文。

- 对每个可复现的问题，给出文件位置、触发输入、预期行为和当前行为。
- 按影响范围排序。区分已观察到的回归和仍需验证的风险。
- 建议一条能区分修正前后行为的最小测试。
- 缺少复现细节时，按需使用 `bug-report` 整理已知证据。

Report actionable findings in order of impact. If no defect is confirmed, summarize the scope and any untested cases. Leave the files untouched.
