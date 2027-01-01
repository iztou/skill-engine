# Skill Engine

[English](README.md) · **简体中文** · [技术文档](README.zh-CN.md#技术文档)

**在本机整理 Agent 技能库，让每个 Agent 按任务读取需要的指南。**

同一个 `release-notes` 有三份，Pi 到底用了哪份？删掉 `upgrade-guide`，哪些技能会受影响？Skill Engine 把来源、依赖和实际路由记录放在同一个控制台里。你可以先核对证据，再决定保留、按需加载或停用哪些技能。

[v1.1.0rc13 预发布](https://github.com/iztou/skill-engine/releases/tag/v1.1.0rc13) · macOS / Linux · [MIT](LICENSE) · [离线体验](#离线体验) · [使用自己的技能库](#使用自己的技能库) · [数据与权限](#数据与权限)

## 下载安装

**[下载单文件应用 skill-engine.pyz](https://github.com/iztou/skill-engine/releases/download/v1.1.0rc13/skill-engine.pyz)** · [下载 wheel](https://github.com/iztou/skill-engine/releases/download/v1.1.0rc13/skill_engine_local-1.1.0rc13-py3-none-any.whl) · [SHA-256 校验值](https://github.com/iztou/skill-engine/releases/download/v1.1.0rc13/SHA256SUMS)

适用于 macOS 和 Linux，需要 Python 3.11 或更高版本。下载后在终端进入文件所在目录，首次安装只需运行以下两行，无需克隆仓库。

```sh
python3 skill-engine.pyz install --home "$HOME/.local/share/skill-engine"
python3 "$HOME/.local/share/skill-engine/skill-engine.pyz" console --open
```

控制台打开后可在右上角切换为简体中文。新技能库默认为空，按[添加第一个技能](PORTABLE.zh-CN.md#刚装好为什么是-0-个技能)操作即可开始使用。按 Ctrl+C 停止服务，下次只需运行第二行。已有安装请先查看[备份与升级指南](PORTABLE.zh-CN.md#备份恢复和迁移)。

<details>
<summary>使用 Python 虚拟环境安装 wheel</summary>

如需使用虚拟环境，选择此方式即可。下载 [Python wheel](https://github.com/iztou/skill-engine/releases/download/v1.1.0rc13/skill_engine_local-1.1.0rc13-py3-none-any.whl)，在下载目录中运行以下命令。

```sh
python3 -m venv .engine-env
.engine-env/bin/python -m pip install --no-index --no-deps ./skill_engine_local-1.1.0rc13-py3-none-any.whl
.engine-env/bin/skill-engine install --home "$HOME/.local/share/skill-engine"
python3 "$HOME/.local/share/skill-engine/skill-engine.pyz" console --open
```

</details>

## 功能导览

| 工作区 | 观察与测试 |
| --- | --- |
| [工作概览](#工作概览) · 看最近用了哪些技能 | [路由记录](#路由记录) · 追溯一次选择 |
| [Agent 接入](#agent-接入) · 生成客户端入口 | [使用统计](#使用统计) · 核对上下文用量 |
| [技能策略](#技能策略) · 按 Agent 设置加载方式 | [混合路由](#混合路由) · 跟踪补查和分段读取 |
| [技能来源](#技能来源) · 查明同名技能的生效版本 | [任务评价](#任务评价) · 区分漏加载和多余加载 |
| [技能治理](#技能治理) · 精简前检查依赖和损失 | [运行与优化](#运行与优化) · 模拟策略切换 |
| [组合管理](#组合管理) · 共用入口，保留 Git 更新 | [检索调试](#检索调试) · 测试一句话会选中谁 |

以下 12 张图均截自本地运行的控制台。独立安装可打开其中 11 个页面，[组合管理](#组合管理)需要兼容的 Skills Manager 库。混合路由和任务评价需要[混合会话记录](RUNTIME.zh-CN.md#体验混合路由与任务评价)。截图使用隔离示例库，客户端检测、跨日记录、回执和任务评价使用演示数据。图中数字用来说明如何读数，实际表现取决于你的技能和任务。

### 工作概览

**先看哪些技能经常被选中。** 按 Agent、请求来源和时间筛选，左侧趋势图显示每天的命中与其他请求，右侧列出常用技能。点击「全部记录」可追查某次选择。

图中一周有 67 次请求，55 次命中，只有 42 次随路由读取正文。其余 13 次命中了已经常驻的技能，无需再次附上指南。命中率反映路由行为，选得对不对还要看反馈和[任务评价](#任务评价)。

![工作概览显示七天的路由趋势、五个常用技能和最近一次 release-notes 命中](screenshots/zh-CN/overview.png)

### Agent 接入

**给不同客户端生成各自的入口。** 在卡片里查看是否检测到客户端，以及入口支持的自动触发、附加上下文、分段补读和注入回执。可以按需生成 Hook、扩展或命令行入口，也能单独暂停某个 Agent 的路由。

图中已经为 Codex 生成入口，Claude Code 只完成了检测。生成入口后，还要让客户端加载它或通过它启动任务。控制台不会自动改写客户端配置。[接入步骤](INTEGRATION.zh-CN.md) · [自研 Agent 示例](examples/custom_agent/README.zh-CN.md)

![Agent 接入页列出六种身份，区分已检测、已生成和每个入口支持的能力](screenshots/zh-CN/agents.png)

### 技能策略

**让同一个技能在不同 Agent 中采用不同规则。** 选择 Agent 后，可以搜索技能、批量修改，或恢复「继承默认」。表格同时显示当前生效的状态和判断依据。

图中的 Codex 视 `change-review` 为常驻，按需读取 `release-notes`，并禁用 `bug-report`。Pi 仍可使用 `bug-report`。「常驻」适用于宿主已加载的指南，引擎命中时不再重复附加。这里的规则只作用于经过该工作区的请求，不修改磁盘部署。

![Codex 技能策略展示常驻、按需、禁用三种状态，并已勾选两项准备批量设置](screenshots/zh-CN/policies.png)

### 技能来源

**查清当前加载的是哪一份文件。** 通过「自动发现」查找候选目录，也可以手动登记可信来源、限定适用的 Agent 和优先级。保存前先核验路径、版本与影响范围。

图中的 Pi 有三份 `release-notes`，生效的是 `Product Docs` 提供的 `2.1`。点击「详情」可比较候选来源与部署路径。这类普通目录的文件更新后，下次请求直接读取当前内容，不保留可回滚的版本。只有登记的多实现组支持在「更新与恢复」中审核变化和回滚已批准的版本。[同名来源如何选择](SOURCES.zh-CN.md) · [更新与恢复](UPDATES.zh-CN.md)

![技能来源页显示 Pi 有三个 release-notes 来源，按来源规则选用 Product Docs 2.1](screenshots/zh-CN/sources.png)

### 技能治理

**删除技能前，先看谁还在依赖它。** 本地分析会对照指南正文、脚本、附件、引用关系和部署记录，列出相同副本、功能重叠与需要保护的依赖。点开精简建议，逐项核对**为什么建议精简、由谁承接、可能损失什么**。

四个示例中，`release-notes` 在处理不兼容变更时会引用 `upgrade-guide`，因此后者被标为「保留」。分析不会自动删除文件。相似度只是复核线索，也无法证明模型已经掌握某项技能。[阅读治理报告](GOVERNANCE.zh-CN.md) · [精简建议的三个问题](GOVERNANCE.zh-CN.md#精简建议的三个问题)

![四个技能的本地分析清单，upgrade-guide 因被 release-notes 引用而受到依赖保护](screenshots/zh-CN/governance.png)

### 组合管理

**给相关技能一个共用入口，同时保留各自的 Git 更新能力。** 目前仅在 Skills Manager 兼容库中显示，支持 `ponytail-audit` 与 `ponytail-review` 这一组试点。组合后的 `ponytail-quality` 按任务范围选择全仓审查或变更审查指南。

先核对两个原件、共享使用方和部署范围。确认组合后，共享目录只部署组合入口。原件仍由 Skills Manager 更新，更新后可以预览差异并同步。解除组合会恢复两个原件的部署。默认仅可预览，写入需要显式指定可信的管理器 CLI 并确认。[试点条件与恢复步骤](COMPOSITION.zh-CN.md)

![组合管理把全仓审查和变更审查两个 Git 原件指向 ponytail-quality，并列出共享部署范围](screenshots/zh-CN/composition.png)

[返回功能导览](#功能导览) · [离线运行示例](#离线体验)

### 路由记录

**定位一条请求为什么命中、漏选或被拦截。** 用技能名、Agent、决策或加载方式筛选，打开「详情」核对来源和读取量，再标记「命中正确」「选错技能」「不应触发」或「应触发未命中」。

对照图中的两条 `release-notes` 记录，Codex 读取了本地目录版本，Pi 读取了 `Product Docs` 版本。最近 10,000 条记录保留路由元数据，不保存任务原文和技能正文。提交反馈不会自动改写策略。[记录与反馈](OBSERVABILITY.zh-CN.md)

![今天的路由记录包含 Codex 与 Pi 选用的不同版本，以及常驻命中、未命中和已拦截的请求](screenshots/zh-CN/records.png)

### 使用统计

**长指南分段读取后，到底少返回了多少内容？** 选定时间范围，对照「完整正文」或旧版 12,000 B 上限，再按技能查看首次注入和后续补读的字节数。

图中 25 次首次注入（30,456 B）加上 4 次补读（4,855 B），实际合计 35,311 B。与每次都发送完整正文（共 169,896 B）相比，这次回放少返回 134,585 B，全部来自长指南 `export-checklist`。没有注入回执的内容单列在「仅返回」，不计入净节省。这里统计 UTF-8 字节，不能直接换算成模型 Token 或费用。[用量计算方法](USAGE.zh-CN.md) · [分段读取](SEGMENTS.zh-CN.md)

![使用统计将首次注入和按需补读相加，展示 35,311 B 实际合计，并把未确认的返回量单列](screenshots/zh-CN/usage.png)

### 混合路由

**沿着同一回合，看 Agent 从候选列表读到了哪些内容。** 首轮先给出候选，信息不足时可以主动补查，再按需读取指南片段。调用明细记录每次操作、分段、返回量和耗时。

图中同一回合三次请求 `release-notes` 第 1 段。标为「省去重复」的那次只返回 41 B 的提示，少发了 662 B。另两次虽然「缓存命中」，仍返回了完整的 703 B。普通 Hook 和检索调试的请求可在[路由记录](#路由记录)查看。运行 `python3 -B examples/demo/hybrid_demo.py` 即可[创建一个混合回合](RUNTIME.zh-CN.md#体验混合路由与任务评价)，查看首轮预览和技能读取。

![混合路由显示首轮预览、主动补查、分段读取和缓存命中，同一段的重复返回减少了 662 B](screenshots/zh-CN/hybrid.png)

### 任务评价

**把任务完成情况和技能选择分开判断。** 可以按回合复核结果，结合断言或人工验收，区分「需要却没读」「无需却读取」「上下文已有」等情况。未验收的零读取不会自动算成无需技能。

这组演示里，8 个回合有 7 个通过。需要技能的 5 个回合中，1 个漏读了 `upgrade-guide`。另有 2 个回合无需技能，其中 1 个仍读取了 `bug-report`。剩下的 1 个回合已在上下文中拿到了指南。这组回放没有调用外部模型，缺少的 Token 和对照数据保留为 `N/A`。在[混合示例](RUNTIME.zh-CN.md#体验混合路由与任务评价)中，可以核对终端打印的发布规则，给这个回合保存一条人工评价。

![任务评价中同时显示任务通过率、必要技能漏加载率、不必要加载率，以及缺少 upgrade-guide 的回合](screenshots/zh-CN/evaluation.png)

### 运行与优化

**切换常驻或按需之前，先用一条任务试算。** 引擎为每个启用的 Agent 单独统计最近 90 天的记录。只要其中至少 14 天有日常请求，就会结合频次、用量和反馈给出部署建议。测试、调试和待分类记录都不计入观察期。

图中 Codex 在 15 个活跃日里命中了 19 次 `release-notes`，后者因此被列为「核心常驻」候选。点击「模拟切换」可以比较两种策略的路由决策和首次附加字节数，现有策略和部署保持不变。原生调用可能绕过引擎，不能仅凭零记录判定技能闲置。[建议的判定顺序](OBSERVABILITY.zh-CN.md#建议的判定顺序)

![运行与优化展示 Codex 的 15 个有效观察日、反馈分布和各技能的部署建议与模拟切换按钮](screenshots/zh-CN/insights.png)

### 检索调试

**用一句真实任务检查引擎会选中谁。** 选择 Agent，输入任务，按需勾选「读取按需正文」。展开「决策依据」可查看命中的词、任务意图、候选分差和门槛。调试不会请求外部模型，也不会执行技能脚本。

> 编写 release notes，向用户解释新增的 Markdown 导出功能，并说明如何升级。

这句话同时提到发布说明和升级。在四个示例技能中，`release-notes` 得分 117，`upgrade-guide` 得分 3。分数用于排序，不能解释为成功概率。改写任务或切换 Agent 后，可再次运行并对比结果。

![检索调试展开了任务意图和命中词，release-notes 排第一，upgrade-guide 排第二](screenshots/zh-CN/routing.png)

[返回功能导览](#功能导览)

## 离线体验

在 macOS 或 Linux 的源码根目录运行以下命令，用临时工作区打开仓库自带的[四个示例技能](examples/demo/README.zh-CN.md)。只需 Python 3.11+，无需模型、API 密钥或 Skills Manager。

```sh
SE_HOME="$(mktemp -d)/engine"
./setup.sh --standalone --home "$SE_HOME" --library "$PWD/examples/demo/skills"
SE_APP="$SE_HOME/skill-engine.pyz"
SE_WORK="$SE_HOME/workspace"
python3 "$SE_APP" console --open
```

控制台首次打开时默认显示英文。在右上角的语言菜单选择「简体中文」，当前标签页会记住选择。切换时会重新加载当前页面，需要保留的治理标记请先导出。技能名称、文件内容和输入文本均保留原文。

1. 打开「检索调试」，选择「通用 Agent」，粘贴[上面的任务](#检索调试)，点击「运行检索」。再去「路由记录」查看这条控制台调试请求。
2. 打开「技能治理」，在逐项清单中点开 `upgrade-guide`，查看 `release-notes` 对它的引用。

新工作区没有历史数据，截图里的额外技能和跨日记录也不会随安装导入。想直接试用，可以另开终端运行[六道离线路由题](QUALITY.zh-CN.md#运行离线示例)或[混合路由与任务评价](RUNTIME.zh-CN.md#体验混合路由与任务评价)。两个示例各自使用独立的临时工作区。

按 Ctrl+C 停止控制台。链接含临时访问令牌，请勿分享。还可以在同一终端使用命令行或只读视图。

```sh
python3 "$SE_APP" doctor
python3 "$SE_APP" route release-notes --read
python3 "$SE_APP" governance
python3 "$SE_APP" console --governance-only --open
```

`doctor` 应显示 `backend=directory`。只读视图只显示「技能治理」，适合单独核对现有库或历史备份。

## 使用自己的技能库

| 现有环境 | 从哪里开始 |
| --- | --- |
| 一个包含多个 `技能名/SKILL.md` 的目录 | 换一个新的 `SE_HOME`，把安装命令的 `--library` 换成技能库的绝对路径。独立应用会记住这个位置。[独立安装与迁移](PORTABLE.zh-CN.md) |
| 已有 Skills Manager 1.51 兼容库 | 在源码根目录运行 `python3 -B -m skill_engine governance`，只读分析本机中央库。使用 `python3 -B -m skill_engine console --open` 打开完整控制台。[上游核验和备份](GOVERNANCE.zh-CN.md) |
| 想接到现有 Agent | 从 [HTTP 回环示例](examples/custom_agent/README.zh-CN.md) 开始，也可以使用 [Hook、MCP 和代理](INTEGRATION.zh-CN.md)。每种入口都由使用者选择启用 |

`--home` 对应安装根目录，`--library` 指向技能文件夹。独立安装会生成自己的配置和工作区，不会替你注册客户端、修改 Hook 或部署示例。

## 可选的语义检索

基础模式使用标准库、词法和规则。需要本地语义模型或 MCP SDK 时，再从源码目录运行以下命令。无参数的 `./setup.sh` 会联网安装依赖并下载约 129 MiB 的模型文件，固定版本并校验摘要。建议使用 uv 或 Python 3.13，当前固定的语义依赖要求 Python 3.12+。

```sh
./setup.sh
./engine governance --home "$SE_HOME" --workspace "$SE_WORK" --model "$PWD/.models/mini"
./engine search "整理版本变更和升级步骤" --home "$SE_HOME" --workspace "$SE_WORK"
```

以上命令沿用离线体验的 `SE_HOME` 和 `SE_WORK`。如安装时指定了其他工作区，请把 `SE_WORK` 设为安装结果中的 `workspace`，以便检索沿用同一套禁用规则，治理读取该工作区已有的使用统计。源码脚本 `./engine` 为 `search`、`route`、`console` 等命令附加本地模型。`governance` 默认不使用模型，需要显式指定 `--model`。应用版本为 1.1.0rc13，治理分析版本为 1.4。默认路由策略为 `stable`。[历史评测及限制](QUALITY.zh-CN.md)

## 数据与权限

| 操作 | 数据去向 |
| --- | --- |
| 本地检索与只读治理 | 默认在本机处理，不向模型服务提交内容，不执行被分析技能的脚本。导出的报告可能含路径、简介和原文摘录 |
| 上游核验 | `--online` 会查询候选仓库及版本。另加 `--search-github` 才会用技能名搜索。核验依赖 Git |
| 客户端与代理 | Hook 返回的参考内容可能进入模型对话。启用代理后，上游会收到原请求及选中的补充内容。摘要模式只限制补充部分 |

只加载你信任的技能。HTTP 服务绑定本机回环地址，建议设置 `SKILL_ENGINE_TOKEN`。[安全与隐私](SECURITY.zh-CN.md) · [接口契约](CONTRACT.zh-CN.md) · [共享运行时](RUNTIME.zh-CN.md)

## 开发和分发

```sh
python3 -B -m unittest discover -s tests
python3 -B build_zipapp.py
```

第二条命令生成 `dist/skill-engine.pyz`。源码不含已构建的安装包，发布附件的用法和校验方法见[发布与验证](RELEASE.zh-CN.md)。[项目许可](LICENSE) · [第三方说明](THIRD_PARTY_NOTICES.zh-CN.md)

## 技术文档

| 你想做什么 | 专项指南 |
| --- | --- |
| 试用或迁移 | [四个技能的离线示例](examples/demo/README.zh-CN.md) · [安装、备份与迁移](PORTABLE.zh-CN.md) |
| 接入 Agent | [Hook、MCP 与代理](INTEGRATION.zh-CN.md) · [接口契约](CONTRACT.zh-CN.md) · [自研 HTTP 适配器](examples/custom_agent/README.zh-CN.md) · [协作选读](examples/custom_agent/COOPERATIVE.zh-CN.md) |
| 整理技能库 | [来源与多实现](SOURCES.zh-CN.md) · [更新与恢复](UPDATES.zh-CN.md) · [只读治理分析](GOVERNANCE.zh-CN.md) · [组合管理试点](COMPOSITION.zh-CN.md) |
| 追溯路由和核对用量 | [共享运行时](RUNTIME.zh-CN.md) · [分段读取](SEGMENTS.zh-CN.md) · [用量与回执](USAGE.zh-CN.md) · [反馈与部署建议](OBSERVABILITY.zh-CN.md) |
| 验证路由效果 | [评测方法](QUALITY.zh-CN.md) · [冻结结果](QUALITY_RESULTS.zh-CN.md) · [报告回归测试](tests/fixtures/README.zh-CN.md) |
| 复核发布内容 | [安全与隐私](SECURITY.zh-CN.md) · [构建与验收](RELEASE.zh-CN.md) · [第三方说明](THIRD_PARTY_NOTICES.zh-CN.md) |
