# 四个技能的离线示例

[English](README.md) · **简体中文** · [技术文档](../../README.zh-CN.md#技术文档)

在项目根目录运行以下命令。只需 Python 3.11 或更高版本，使用临时安装目录，直接读取仓库中的示例。无需安装 Skills Manager 或下载模型。

```sh
SE_HOME="$(mktemp -d)/engine"
./setup.sh --standalone --home "$SE_HOME" --library "$PWD/examples/demo/skills"
python3 "$SE_HOME/skill-engine.pyz" doctor
python3 "$SE_HOME/skill-engine.pyz" route release-notes --read
python3 "$SE_HOME/skill-engine.pyz" governance
```

路由会精确选中 [release-notes](skills/release-notes/SKILL.md) 并返回指南。引擎读取指引，撰写发布说明仍由调用方完成。

## 看懂治理建议

四个技能形成六对比较。使用默认关键词分析时，重点查看两种引用。

| 发起方 | 引用对象 | 核对重点 |
|---|---|---|
| [release-notes](skills/release-notes/SKILL.md) | [upgrade-guide](skills/upgrade-guide/SKILL.md) | 处理不兼容改动时要梳理迁移步骤，因此建议保留升级指南。发布说明还引用了[核对表](skills/release-notes/references/checklist.md) |
| [change-review](skills/change-review/SKILL.md) | [bug-report](skills/bug-report/SKILL.md) | 仅在需要整理复现证据时使用，属于可选引用 |

如需查看界面，继续在同一终端运行下面的命令。控制台默认显示英文，可从右上角的语言菜单切换到「简体中文」。按 Ctrl+C 停止服务。

```sh
python3 "$SE_HOME/skill-engine.pyz" console --governance-only --open
```

要体验「检索调试」，重新运行上面的命令并移除 `--governance-only`。输入「编写 release notes，向用户解释新增的 Markdown 导出功能，并说明如何升级。」查看候选排名。

安装记录指向当前示例目录。若要修改示例，先把 `examples/demo/skills` 复制到临时目录，再将 `--library` 指向副本。控制台链接包含访问凭据，导出的报告可能包含本机路径，请勿直接分享。

## 离线评测与混合会话

在项目根目录分别运行这两个示例。它们各自创建临时工作区，退出时清理。

```sh
python3 -B examples/demo/evaluate.py
python3 -B examples/demo/hybrid_demo.py
```

[离线评测](../../QUALITY.zh-CN.md#运行离线示例)逐题核对四个应命中的任务和两个无需技能的任务。第二条命令在终端打印 `release-notes` 的发布规则和私有链接。按[混合路由与任务评价](../../RUNTIME.zh-CN.md#体验混合路由与任务评价)核对读取结果，保存评价后按 Ctrl+C 退出。仅检查读取流程时，在第二条命令末尾加 `--check`。
