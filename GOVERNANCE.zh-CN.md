# 技能治理与只读分析

[English](GOVERNANCE.md) · **简体中文** · [技术文档](README.zh-CN.md#技术文档)

先用[四项离线示例](examples/demo/README.zh-CN.md)体验分析。安装后的应用可用 `python3 "$SE_APP" console --governance-only --open` 查看报告。已有 Skills Manager 库的用户也可在源码目录执行 `python3 -B -m skill_engine console --governance-only --open`。这两种只读入口都不需要下载模型。

分析模块覆盖 1.2 资产盘点、1.3 上游追踪、1.4 依赖与精简建议。报告标记 `analysis_version=1.4`、`schema=1`。这里的版本号仅指分析格式，应用版本由 `--version` 显示。

## 使用

以下命令使用源码入口，需先按[安装说明](README.zh-CN.md#可选的语义检索)准备虚拟环境。默认库位于用户目录，切换到独立安装时请显式指定安装根目录。

```sh
# 当前 Skills Manager 库，本地分析并将 JSON 发到标准输出
./engine governance

# 本地 MiniLM，仅使用已验证的模型文件。工作区参数只读取既有事件库
./engine governance --model .models/mini --workspace .console

# 其他中央库或已执行 install 的独立安装根
./engine governance --home /path/to/installation

# 备份只读控制台，默认不使用当前用户的安装记录
./engine console --governance-snapshot /path/to/backup --open

# 加入独立的来源线索。联网按钮仍需单独确认
./engine console --governance-snapshot /path/to/backup --governance-evidence-home "$HOME" --open

# 可选联网核验。选用私有位置保存结果，分享前先核对摘录和本机路径
private_dir="$(mktemp -d)"
./engine governance --snapshot /path/to/backup --evidence-home "$HOME" --online --model .models/mini > "$private_dir/review.json"

# 无需网络，使用已有可信 Git 克隆的提交树，忽略工作区未提交内容
./engine governance --snapshot /path/to/backup --lock /path/to/skills-lock.json \
  --repo owner/repository=/path/to/clone --instructions /path/to/AGENTS.md
```

没有本地模型或项目虚拟环境时，可用 `python3 -B -m skill_engine governance` 或 `python3 -B -m skill_engine console --governance-only`。独立安装默认分析自己的库，指定独立安装的 `--home` 时会读取该安装工作区中已有的使用统计。`--workspace` 可选择另一个统计来源。分析不会新建或升级数据库。普通 CLI 默认只用文件、词法、结构和规则，不下载模型。语义模式只把简介或短摘要交给本地模型，向量保存在内存中。

**输入边界**

- `--snapshot` 必须指向含 `skills-manager.db` 与 `skills/` 的备份。登记路径只用其目录名，缺失文件不从现库补齐。未读取备份中的操作记录。没有当时的链接与开关证据时，Codex 状态为未知，部署记为仅登记。备份与 `--workspace`、`--project` 互斥。
- 实时库检查登记部署、软链接、复制目录、共享路径、同名冲突、Codex 入口与禁用配置。共享目录只表示其他宿主可能看到该目录。已验证的应用适配器单独列在 `applications`，不加入中央库计数。其他宿主内部开关可能无法观察。
- 实时 Skills Manager 默认查用户的安装锁、已知插件仓库与 AGENTS.md。独立目录和备份需要显式 `--evidence-home` 才会查这些额外线索。可重复传 `--lock`、`--instructions`、`--repo`。项目目录仅在指定 `--project` 时纳入命令行检查。
- 本地查看默认不联网。`--online` 只访问候选和历史映射中的 GitHub 仓库，会暴露所查的仓库和版本。额外启用 `--search-github` 才会提交最多五个未解决导入项的名称到公共仓库搜索。搜索限定同名公开仓库，无法证明原始安装来源。控制台不启用名称搜索。
- 普通控制台仍维持原有工作区。专用只读控制台不初始化工作区、登记 Agent 或开放变更接口。后台任务在内存中串行运行，浏览器请求只能选择是否联网，不能自行传入扫描路径。分析不会调用 Skills Manager 写命令、执行技能脚本或修改 Git 克隆。SQLite 的读取使用私有临时副本并核对 WAL。联网仓库使用一次性裸克隆，退出正常分析后清理。
- 完整 JSON 供本机审阅，含路径、部署、标签、简介、标题和少量规则摘录。共享前需脱敏。报告不导出完整指南、个人备注正文、命令行历史或 Git 认证信息。

## 读懂结果

打开「联合评审」从重点配对入手，点技能名核对来源、影响、独有章节与配套文件。「特别关注」可筛选依赖风险、独立展示命令和新版新增的宿主依赖。

| 报告字段 | 含义 |
|---|---|
| `summary.total / git / deployments / paths` | 中央登记、Git 绑定、逻辑部署、按登记路径去重的数量 |
| `matrix` | 按工具登记标识分组，含技能 ID、路径数和实际状态分布 |
| `skills[].candidates` | 已绑定、安装锁、同步文件、插件仓库、文档等来源线索 |
| `skills[].upstream` | 本次核对的仓库、子路径、提交、证据、历史和文件差异。原有绑定字段保持原义 |
| `skills[].requires / required_by / instructed` | 静态引用、强依赖调用方、指令保护。可选引用不自动保护被引用项 |
| `skills[].usage` | 按名称汇总现有正常选择和反馈，排除调试、测试和未确认流量。不观察其他宿主的原生调用 |
| `skills[].advice` | `action` 为当前优先处理项，`retention` 为本地保留判断。恢复来源与保留原件可以同时成立 |
| `skills[].advice.assessment` | `intent` 是评估方向，`why`、`successor`、`losses` 分别说明理由、承接方和可能损失 |
| `summary.simplification` | 计入精简复核的技能数、各方向数量、附件复核数和承接状态分布。排除已忽略建议 |
| `relations[]` | 仅列发生关联的技能对。其余可读配对按未检出关联计数，未检出不能证明完全独立 |

**来源。** 已知 Git 绑定优先。安装记录与当前地址的有效性分开验证。声明匹配后再核对主文件、配套文件和执行位。公开仓库反查或同名目录仅构成候选。若多个入口同名，则检查是否有唯一目录曾包含本地版本，仍有歧义时保留冲突。迁移需看到同次新增、相同对象或历史镜像映射。判定合并需同时有旧文件删除、新主题资料新增及现有主指南引用。仅路径缺失、历史截断、网络失败或无权限都不能推出已废弃。

**关系。** 完整目录指纹、主指南、词对与章节、语义近似、角色分工、工具及条件冲突分别取证。覆盖比例是双方正文中连续词对的交集占比，不是能力百分比。单向覆盖要求完整正文包含并排除被覆盖项的独有配套文件。相似度只参与候选发现。`review_together` 包括互补和冲突，`combination` 的判断更窄。两者均不生成新技能。

**建议。** 脚本、规则、引用、用户指令、预设、备注或重要反馈会影响判断。上游合并仅在调用方全部属于同一批次时允许建议整组承接，未知部署使其无法直接确认就绪。未确认的用户入口、同名冲突、外部应用接管或不完整指纹会限制移除建议。归档、简化静态展示和共用入口均需人工确认。没有使用记录不会被当成闲置。未对模型原生替代能力作评判。

**偏好。** 详情页可标记保留或忽略，默认只在本页内存生效，导出后可重新导入。用 `--preferences preferences.json` 让 CLI 读取同一格式。键为技能 ID，值包含 `value`（`keep` 或 `ignore`）和完整内容指纹 `hash`，放在 `{"schema":1,"decisions":{}}` 的 decisions 下。内容变化后旧偏好跳过。原始证据不会被抹去。

## 精简建议的三个问题

在「精简候选」中选择一项。列表包括主技能承接、归档评估、相同副本移除、联合入口、速查入口五类。数量按技能计，两个技能相互建议共用入口时会出现两行。「优先复核附件」进一步筛选需要确认本地资料的项目。

**为什么这样建议？** `why` 解释本地取舍。上游已撤下、确认历史目录与本地相同且未发现保护条件，才会进入归档评估。还有附件时，`intent=archive` 表示曾评估归档，`action=review` 和 `retention=review` 表示先复核、暂缓归档。完整副本至少保留一个代表。执行更新、覆盖或删除始终不在分析范围内。

**由谁承接？** `successor.answer` 给出结论，`targets` 指向本次扫描内的技能 ID、名称和可选资料路径。相似度不能单独产生承接方。根据 `status` 区分证据强度。

| 状态 | 可确认的范围 |
|---|---|
| `conditional` | 上游主技能已引用承接资料，仍须核实本地版本、部署、组内调用和改写内容 |
| `duplicate` | 保留完整同指纹副本，原入口别名可能失效 |
| `partial` | 另一项包含原正文，或同类任务存在共同步骤。仅供比较，完整替代能力未确认 |
| `joint` | 可评估共用入口，分工、参数、工具和更新源仍需保留 |
| `none` | 没有核实的替代项。若仍有用途，保留原入口 |
| `retained` | 保留原件或按需调用，不发生交接 |

**可能失去什么？** `losses[]` 中的 `kind` 区分正文、附件、脚本、迁移差异、名称、依赖和部署等风险。`path` 为包内相对路径，`line` 从 1 起算，0 表示未引用具体行。每项最多抽取三条正文、三个附件样本。会跳过示例、围栏代码、疑似敏感内容和可能断章取义的跨行片段。对比入口中完全相同的文字不列为独有要点。附件会先比对文件指纹，脚本不执行。这些证据无法证明模型表现等价。报告可能含本地资料摘录，分享前需检查。

上游合并时，`upstream.material_transfer` 按 Git 对象与执行位区分原样保留、同名内容变化、未找到同名或相同内容的文件、无法核实四种情况。文件改写或改名都可能保留原用途。某个调用方因依赖或用户偏好无法迁移时，会继续保护其依赖的组内入口。

## 限制与验证

一次盘点最多 4,096 个技能或独立目录入口。每包最多 2,048 个条目、32 MiB，主文件和 SYNC.md 各 256 KiB。遇到链接、缺件或超限会标出不完整，不能据此认定副本相同。512 个以上可读入口会明确跳过全量配对。Git 核验以仓库和分支复用快照，每批至多 32 个仓库分支，临时克隆最多追溯 1,600 个提交，主文件历史查重最多 160 次变更。网络失败和历史不完整会降低结论强度。

```sh
python3 -B -m unittest discover -s tests -p 'test_governance*.py'
python3 -B -m unittest discover -s tests -p test_simplification_review.py
python3 -B -m unittest discover -s tests -p test_console.py -k governance
node tests/governance_browser.cjs
```

浏览器测试另需本机 Chrome 和 Playwright。打包测试会在独立安装后运行治理命令，并校验网页资源随应用发布。[三问验收工具](tools/review_simplification.py) 使用冻结输出及原始快照核实文件、行号和承接目标，不需要人工标签。[历史对照工具](tools/compare_governance.py) 需要使用者提供各阶段的私有快照和记录。公开版没有附带任何个人输入。
