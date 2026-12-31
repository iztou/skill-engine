# 组合管理试点

[English](COMPOSITION.md) · **简体中文** · [技术文档](README.zh-CN.md#技术文档)

一个可独立运行的 `ponytail-quality` 入口，两个由 Skills Manager 继续更新的 Git 原件。试点针对已在共享目录部署这两项的 Skills Manager 用户。公开源码不附带原始指南，示例库也不会部署或接管任何技能。可以先运行[隔离测试](#复验)。

## 查看方案

普通控制台的「组合管理」可查看状态、来源、影响范围、操作记录和逐行差异。「技能治理」的联合评审中也可从这对候选进入。启动时未指定可信 CLI 时只能预览组合操作。只读治理控制台、备份视图和独立技能目录没有组合写入口。

```sh
./engine console --open
./engine composition status
./engine composition preview create
```

试点限定两个同仓同分支、同提交、分别位于 `skills/ponytail-audit` 和 `skills/ponytail-review` 的 Git 原件。两者要有相同的共享软链接部署范围，不属于预设。拒绝接管同名目录、复制部署、不可核实的附件或显式禁用的入口。纯预览根据已知共享路径列出可能的使用方。实际切换前再用 CLI 核对安装情况。

## 两种审查范围

| 请求 | 模式 | 读取 |
|---|---|---|
| 全仓、包、目录审查或跨模块冗余检查 | `repository` | `references/audit.md` |
| PR、提交、差异或工作区修改 | `changes` | `references/review.md` |

标准包仅有一个 `SKILL.md` 和两份 Markdown 参考文件。主入口明确只出报告、范围不清时先澄清。每份参考保留对应上游正文的字节和换行。主入口含参考文件指纹，使旧选择和旧段落引用在更新后失效。已载入会话的内容无法撤回。

## 确认、更新与恢复

- Skills Manager 负责 Git 更新。Engine 打开组合页或执行「重新检查」时比较本地原件。没有后台拉取，也不需要运行 Engine 才能原生使用组合包。
- 要开放写入，启动普通控制台时显式传入 `--composition-cli` 和可信的 Skills Manager 1.51 可执行文件绝对路径。只支持当前 HOME 默认库和共享目录。界面只接收操作名和预览凭证，不能提交可执行路径、仓库或任意命令。
- CLI 也支持 `composition preview <操作>` 和 `composition apply <操作> --confirm <本次预览凭证>`。两次调用须使用相同的 `--composition-cli`。操作包括 `create`、`sync`、`restore`、`recover`。确认前会复核原件 ID、绑定、内容、发布版本、部署目录和共享使用方。变更后旧凭证作废。
- 首次确认后本地登记一次，按原部署范围替换两个共享链接。撤下共享链接会影响所有读取它的 Agent。CLI 分步执行，中间可能短暂无入口。不会强制删除编辑过的副本。核验失败时尝试恢复，若恢复也受阻则保留中断日志。
- 在 Skills Manager 更新两个原件后，选择「重新检查」和「预览更新」。两个提交不一致时先补齐。组合正文有变才刷新本地包，始终沿用原 ID。只有提交变化时仅记录新版本。同步不主动部署或撤部署。来源凭据、脚本和外部资源不进入生成包。
- 「解除组合」恢复两个当前 Git 原件的部署，保留已撤部署的本地组合登记和历史，便于重用。它保留上游更新。新附件等不兼容变更会阻止重建，解除前须检查新增内容。
- 「恢复中断操作」使用日志与完整目录快照还原操作前版本。若发现第三方编辑、原件身份变化或部署冲突，先保留文件、修复冲突再重新预览。跨 CLI、文件系统和数据库的操作没有整机事务保证。

管理记录位于所选库的 `.skill-engine/compositions/ponytail-quality/`。其中 `source/ponytail-quality/` 是稳定本地来源，`versions/` 按内容保存完整包，`state.json` 记录组合关系、版本和最近操作，执行期间保存待恢复日志。不要直接编辑生成目录。实际的 Skills Manager 变更经 CLI 完成，Engine 不直接写它的数据库。

## 发现和兼容边界

激活时，Engine 在排序前过滤原件。按旧名称请求会转向组合入口并携带模式，原件 ID 及旧授权不能读取原件。解除后原件正常可见，未部署的组合登记不参与检索。管理盘点保留三条记录。组合生效期间不再推荐同一对，解除后分析仍可能把原件列为候选。历史备份不会借用现有组合状态。

Codex 原生只发现实际部署的入口。旧斜杠命令在原生宿主中不保证可用，其他技能说明中的旧名称不会自动改写。外部脚本若直接扫描中央库仍能看到 Git 原件。仓库中的 [发现适配器](tools/composition_discovery.py) 支持 `search`、`--read` 和 `load`，通过 Engine 检查可见性。使用该适配器需要单独配置，不会自动替换现有的技能发现入口。可见性控制无法限制有权限的程序直接读取磁盘。

## 复验

```sh
python3 -B -m unittest discover -s tests -p 'test_composition*.py'
```

如已在 macOS 准备了有权使用的原件和可信的 CLI，可选择在临时库里运行以下集成试验。此步骤不会用于安装示例。

```sh
.venv/bin/python -B tools/verify_composition.py \
  --cli "$HOME/.skills-manager/bin/skills-manager-cli" \
  --skills "$HOME/.skills-manager/skills" \
  --codex "$(command -v codex)" --browser
```

真实验收脚本使用 macOS 的 `sandbox-exec`。它只复制两个原始指南和 CLI，独立设置 HOME、Git 配置与库，限制 CLI 和 Codex 写入临时目录并拒绝外连。两项来源指向同一个临时 Git 仓库。可选 `--browser` 依赖 Chrome 和 Node.js 可解析的 Playwright，`--screenshots <新目录>` 保存界面截图。`--codex` 只查询本地技能清单。`--catalog` 只读库元数据用于排名回放，省略 `--model` 时使用词法检索。基础流程只需要 `--cli`、`--skills` 及 Git。
