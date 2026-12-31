# 共享本地模型与分段补读

[English](RUNTIME.md) · **简体中文** · [技术文档](README.zh-CN.md#技术文档)

## 体验混合路由与任务评价

在 macOS 或 Linux 上进入项目根目录，使用 Python 3.11 或更高版本运行[混合路由示例](examples/demo/hybrid_demo.py)。脚本把[四个示例技能](examples/demo/README.zh-CN.md)复制到临时目录，在当前进程中调用混合会话处理程序。示例使用关键词检索，无需下载模型、安装 Skills Manager、启动常驻服务或配置 Agent。

```sh
python3 -B examples/demo/hybrid_demo.py
```

本轮任务是从 `release-notes` 中查出能否直接发布。脚本用首轮预览返回的引用调用 `load_skill`，在终端打印原文。打开终端里的本机控制台链接，可在右上角切换到「简体中文」。链接包含访问令牌，请勿分享。

1. 在「混合路由」中找到回合编号相同的「首轮预览」和「技能读取」。最近的调用排在最前面。
2. 在「任务评价」中，这一回合显示「首次加载」和「未验收」。点击「评估」，选择「必须加载」，填入 `release-notes`。
3. 核对终端原文是否要求「只返回草稿」。若已找到这条规定，选择「通过」，点击「保存评估」。任务通过率应显示 1 / 1。这里只验收检索结果，未调用模型撰写或发布草稿。

按 Ctrl+C 退出并清除临时工作区及评估记录。只想在终端验证时，运行 `python3 -B examples/demo/hybrid_demo.py --check`。输出的 JSON 会显示一个回合、一次读取和 `"evidence": "unknown"`。脚本随后退出，不监听端口，也不代替用户判定任务是否通过。

## 接入方式

接入实际会话时，宿主需使用[常驻服务的混合会话协议](skill_engine/hybrid_runtime.py)，控制台也要指向同一工作区。宿主用 `initial` 开始回合，可调用 `search_skills` 补查候选，再用本轮引用调用 `load_skill`。写入该工作区的普通 Hook 和「检索调试」请求可在「路由记录」中查看，其中也包括使用 `--shared-root` 的普通 Hook。单独启用语义检索不会产生混合回合。

项目自带的常驻服务依赖 macOS 的 `launchctl`、`~/.skills-manager` 下的技能库和 `./setup.sh` 准备的语义检索环境（Python 3.12+）。它使用源码目录的 `.venv`、`.models/mini` 中的 MiniLM 和 `.console` 工作区。要在 Codex 桌面版使用混合路由，需启动服务，配置 [`UserPromptSubmit` Hook](desktop_entry.py) 和使用 MCP SDK 的[桌面 MCP 适配器](desktop_hybrid_mcp.py)，并用 `.console/codex-desktop/hybrid.enabled` 文件显式启用。示例不会改动这些配置。

Codex 桌面版的常规接入需分别配置 `UserPromptSubmit` 和 `PostToolUse`。其他 Agent 可以通过 `--shared-root` 让 Hook 连接同一台机器、同一用户、同一份项目的常驻进程。现有适配器和 Agent 配置不会自动改写。

在项目根目录运行以下命令可查看服务状态和适配器预览。预览不安装 Hook，也不创建适配器目录。

```sh
./engine service status
./engine connect pi kimi --shared-root "$PWD" --segmented
```

共享服务需要运行支持新协议的版本。刚更新源码时，已运行的旧进程不会热加载新代码。需要在计划切换时重启它。要生成供审阅的独立文件，在第二条命令末尾添加 `--out <新目录>`。Pi 使用 `pi-extension.mjs` 或 `pi-session`，Kimi 提供 `kimi.hooks.toml` 片段。生成后仍需由宿主显式加载，配置方式见 [接入说明](INTEGRATION.zh-CN.md)。

常用安装继续使用用户目录下的 `Library/Application Support/SkillEngine` 套接字。独立测试目录过长时，优先缩短为用户目录下的 `.skill-engine-ipc`，仍超长才使用 `/tmp` 下按用户和主目录隔离的私有目录。连接与监听都验证目录归属和权限。各项目使用不同的套接字。

| 接入点 | 自动触发条件 | 分段补读入口 | 记录依据 |
| --- | --- | --- | --- |
| 混合会话 | 宿主开始一个回合 | `search_skills` 和 `load_skill` | 混合路由调用记录和可选的任务评价 |
| Codex 桌面常规 Hook | 已接入桌面会话、提交用户提示 | 原有 `engine section` 只读命令 | 初次输出确认及 PostToolUse 回执 |
| Pi、Kimi、Claude Code、Codex 通用 Hook | 宿主启用对应扩展或 Hook | `--segmented` 生成当前 Agent 的命令 | 引擎返回 |
| 通用过滤器 | 在调用链中显式执行过滤器 | 同上，需宿主允许只读命令 | 引擎返回 |
| HTTP、MCP、CLI | 客户端主动请求 | `/v1/section`、`skill_section`、`section` | 引擎返回 |
| 模型代理 | 请求经代理转发 | 保持原有摘要或受限正文 | 引擎返回 |

`connect` 的 `clients[].host` 和 `doctor` 的 `host` 按当前接入点报告 `auto_trigger`、`inject`、`section`、`receipts`。这四项说明适配器能做什么。是否已装载、是否允许工具、模型是否采用建议，均由实际宿主决定。HTTP、MCP 进程可以使用相同的工作区策略与补读协议，每个服务进程仍自行管理检索模型。共享模型的入口是本地 Hook。

## 每次请求的边界

- 共享进程复用 MiniLM 会话、元数据向量和有界的内存分段向量。每次请求单独设置 Agent、项目目录和允许清单，重新读取技能库、来源及策略。Agent 身份由适配器参数指定，项目取适配器执行时的工作目录。忽略提示 JSON 中的身份、策略和路径覆盖。
- `--home` 和 `--workspace` 必须与常驻进程一致。默认工作区为 `--shared-root` 下的 `.console`。共享模式拒绝额外的 `--policy` 和 `--hints`，需要独立策略文件的接入点可以直接运行自己的 Hook。私有 Unix socket 仅供当前用户使用。同一用户下的 Agent 名称用于选择策略，不能替代操作系统的权限隔离。
- 动态实现默认按执行检索的进程环境判断可用工具。若宿主与常驻进程的环境不同，可重复指定 `--capability node --capability pandoc`，显式列表会替换自动探测。HTTP、MCP 中的字段名为 `capabilities`。分段续读需要相同的能力声明。
- 连接前发现服务不可用才允许本地冷启动，使用适配器自身的模型设置。已提交后出现超时或错误会放行原任务，避免重复路由和重复记账。来源、工作区或协议不匹配也不会绕过共享进程另行读取。
- HTTP 与 MCP 的 Agent、工作区和项目由启动进程固定。请求不接受 `agent`、`workspace`、`cwd` 或任意文件路径。HTTP 只监听回环地址，令牌及访问条件沿用 [HTTP 接入说明](INTEGRATION.zh-CN.md#http-与-mcp)。

## 分段协议

`route` 默认只返回匹配信息，原有 `--read` 或 `read=true` 仍可读取获准的完整文档。显式使用 `--segmented` 或 `segmented=true` 时，返回有界的 `context`，省略 `document`。短文档完整返回，长文档附目录和 `section`。若两种读取参数同时出现，以分段模式为准。默认上下文上限为 6,000 字节，包含说明、目录、命令和所选正文。分段 Hook 要求 `guide` 模式且预算为 1,536 至 32,768 字节。小预算可能只够容纳目录和入口。

```sh
./engine route '看看最新的编程模型服务质量有没有下滑？' --agent pi --segmented
./engine section "$REFERENCE" index --agent pi
./engine section "$REFERENCE" 3 --agent pi
```

使用返回的 `section.reference` 替换示例中的 `$REFERENCE`。若首次调用指定了 `--home`、`--workspace`、`--policy` 或 `--capability`，补读命令应保留相同参数和工作目录。也可以直接采用 `context` 中生成的命令，将单独的 `N` 替换为目标段号或目录。通用 Hook 的补读命令会包含必要的本地路径，向远程模型提供上下文前请核对允许共享的内容。

| 调用 | HTTP 请求 | MCP 工具 | 参数示例 |
| --- | --- | --- | --- |
| 分段路由 | `POST /v1/route` | `skill_route` | `{"query":"modeldial","segmented":true}` |
| 查看目录 | `POST /v1/section` | `skill_section` | `{"reference":"<section.reference>","part":"index"}` |
| 继续看目录 | 同上 | 同上 | `{"reference":"<section.reference>","part":"index:12"}` |
| 读取一段 | 同上 | 同上 | `{"reference":"<section.reference>","part":"3"}` |

`section.count` 是总段数，`section.initial_parts` 是首次返回的段号。补读参数 `part` 使用字符串。只返回指定段或一页目录及其 UTF-8 字节数。通用引用以 `s1-` 开头，绑定 Agent、技能库、工作区、项目、显式策略路径、能力声明、实现、源文件及内容。每次补读重新检查可见性与当前批准的实现。暂停、禁用、转常驻、内容变更、实现失效或跨作用域时会拒绝读取。可重新路由获取当前允许的版本。桌面旧引用不能用于 HTTP 或 MCP。

## 计量口径

| 状态 | 含义 | 统计字段 |
| --- | --- | --- |
| 已确认 | 桌面专用 Hook 确认已输出正文，补读有校验通过的回执 | `usage.count`、`injected_bytes`、`extra_bytes` |
| 已返回 | 通用适配器或 API 已生成返回内容，无法确认宿主采用 | `usage.returned_count`、`returned_bytes`、`returned_extra_count`、`returned_extra_bytes` |
| 未计量 | 读取过源文档，缺少可归类的输出证据 | `usage.unmeasured` |

节省比例仅统计已确认的测量。摘要可以有返回量而没有源文件读取量。分段详情最多展示最近 128 次补读，总量包含更早的记录。工作区只记录计量元数据和引用摘要，不保存任务、正文、标题或可直接复用的引用。只读环境写账失败时仍可获得获准的补读内容。

服务状态的 `requests`、`contexts`、`errors` 分别统计进程启动后成功处理的路由、带上下文的结果及处理错误。保留的 `injected` 字段只统计桌面接口生成的正文，最终确认以工作区为准。各 Agent 的 P50、P95 取最新 1,024 次服务端处理耗时。`cache` 分列元数据向量与分段向量的命中、未命中及当前条目数。元数据命中包含内存和本地磁盘缓存，分段向量只驻留内存。

Hook 客户端另在已有的私有工作目录 `.console/runtime-metrics.sqlite` 按小时聚合失败计数。`fail_open` 包含 `timeouts`，`fallbacks` 统计服务离线后的冷启动尝试。状态合并当前小时及之前 23 个小时的计数，无须保存命令、提示或错误正文。不可写时跳过该项计量。

## 可复现验证

在装好项目依赖及 MiniLM 文件的源码目录运行。真实客户端测试使用临时 HOME、临时技能库、临时工作区、临时常驻进程和只监听本机回环的模拟模型。不会读取现有 Agent 配置或改动用户的部署。缺少 Pi 或 Kimi CLI 时脚本会明确跳过相应客户端。

```sh
.venv/bin/python -B -m unittest discover -s tests -p 'test_shared_runtime.py'
.venv/bin/python -B -m unittest discover -s tests -p 'test_mcp.py'
.venv/bin/python -B tests/replay_clients.py
.venv/bin/python -B tests/replay_trio.py
```

`replay_trio.py` 要求三个客户端都存在。它将 Codex 的标准输入启动器、Pi 和 Kimi 接到同一进程，逐一确认每个 Agent 都有两条独立记录、一次返回和一次跳过。全部六次请求共用一份 MiniLM。桌面 Hook 的确认注入和回执见[计量说明](USAGE.zh-CN.md)。
