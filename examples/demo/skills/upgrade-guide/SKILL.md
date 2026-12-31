---
name: upgrade-guide
description: 为不兼容变更编写升级与迁移指南，列出验证方法和回退条件。Write an upgrade guide for a breaking change.
---

# 升级指南 / Upgrade guide

先确认起始版本、目标版本和受影响的用户。如果变更范围不明确，列出缺少的版本信息。

- 以一组已知的旧用法和新用法说明差异，保留能解释变化的最小示例。
- 按实际依赖顺序编写迁移步骤，每步都注明可观察的成功信号。
- 说明如何保留原数据，以及何时应暂停升级。未知的恢复路径要明确标记。

Describe the starting state, migration steps and checks. Mark irreversible steps explicitly. Do not run the migration.
