# Skill Engine 接口契约

[English](CONTRACT.md) · **简体中文** · [技术文档](README.zh-CN.md#技术文档)

自研 Agent 从[单文件示例](examples/custom_agent/README.zh-CN.md)开始。将接入点放在宿主提交新任务之前，每轮只路由一次。宿主负责触发、传递参考文本和处理补读。无法提供回调、扩展、工具调用或自定义网关的客户端无法保证自动触发。

## 1. 接入与能力检测

先固定本机受信任的库、工作区、Agent 身份和项目目录，再发查询。每个 HTTP 或 MCP 进程只对应一个身份。CLI 与 Hook 用进程参数传这些值。不同项目或身份使用独立进程和各自策略。

| 入口 | 能力检查 | 接入方负责 |
|---|---|---|
| CLI | `doctor --agent sample` | 从标准输出解析 JSON，单独处理 `section` 的纯文本 |
| HTTP | `GET /health` 检查进程，`GET /v1/doctor` 核对身份与能力 | 设置本机端口和访问令牌，在发送前调用路由 |
| MCP stdio | `initialize`、`tools/list`、`skill_doctor` | 核对工具集合以及参数，显式调用或由宿主编排 |
| 通用 Hook | `connect sample` 只做预览 | 将 `hook` 绑定到新任务事件，按宿主格式交付上下文 |
| 模型代理 | 见[代理协议](INTEGRATION.zh-CN.md) | 固定上游，在请求链路中只插入一次上下文 |

普通成功响应包含整数 `schema=1`、规范化 `agent` 和 `retrieval`（`lexical` 或 `hybrid`）。`doctor` 还返回 `backend`、`skills`、`invalid_entries`、`health`、`modes`、`origins`、`reasons` 和 `host`。健康状态 `check` 提醒检查无效条目或未确认来源。先核对身份和版本再发送用户文本。忽略新增的响应字段，遇到未知架构版本、决策或不完整输出则跳过注入。

**接口能力**与**运行环境能力**分开检测。

| `host` | `auto_trigger` | `inject` | `section` | `receipts` |
|---|---|---|---|---|
| CLI、HTTP、MCP | 否 | 否 | 是 | 否 |
| Codex、Claude Code、Kimi、Pi 的 Hook 模板 | 是 | 是 | 是 | 否 |
| 其他 Hook 或过滤器 | 否 | 是 | 是 | 否 |
| 固定上游的模型代理 | 否 | 是 | 否 | 否 |
| 已接入专用入口的 Codex 桌面版 | 是 | 是 | 是 | 是 |

表中表示接入方式支持的功能。`connect sample` 的 `clients[].host` 描述拟生成的 Hook，`detected` 仅表示 PATH 中存在同名程序，`registered=false` 表示没有注册。预览不会验证第三方客户端是否真实启用了 Hook。`doctor` 返回发起检查的入口能力。Agent ID 建议使用 `[a-z][a-z0-9_.-]{0,47}`，`dsh` 规范化为 `deepseek_harness`，`claude` 规范化为 `claude_code`。

多实现选择使用可选的 `capabilities` 字符串数组，至多 64 项，每项匹配 `[a-z0-9][a-z0-9_.+-]{0,63}`。显式列表完整替换服务端探测，空数组表示没有能力。省略时合并 `SKILL_ENGINE_CAPABILITIES` 的逗号分隔值与固定名单中的本机程序、模块。CLI 可重复使用 `--capability NAME`。显式空列表请使用 HTTP 或 MCP。宿主应只报告当前沙箱实际可用的能力，忽略用户文本里声称拥有的工具。

## 2. 操作和字段

CLI 的下列命令均可传 `--home`、`--agent`、`--workspace`、`--policy`。独立安装用法见[安装与迁移](PORTABLE.zh-CN.md)。各操作只接受表内字段，不能通过请求体指定身份、工作区、策略或任意文件根目录。

| CLI | HTTP | MCP | 必填参数 | 可选参数 |
|---|---|---|---|---|
| `doctor` | GET `/v1/doctor` | `skill_doctor` | 无 | 无 |
| `search QUERY` | POST `/v1/search` | `skill_search` | `query` | `limit` |
| `route QUERY` | POST `/v1/route` | `skill_route` | `query` | `limit`、`read`、`segmented`、`capabilities` |
| `load NAME` | POST `/v1/load` | `skill_load` | `name` | `file`、`lines`、`query`、`implementation_id`、`capabilities` |
| `section REF PART` | POST `/v1/section` | `skill_section` | `reference`、`part` | `capabilities` |
| `sources [NAME]` | 无 | 无 | 无 | `name`，只在本机检查来源和路径 |

请求为 UTF-8 JSON 对象。通用字符串非空，最长 8192 字符，不含空字符。`limit` 为 1 到 20 的整数，默认 3。`read`、`segmented` 为布尔值，默认关闭。CLI 使用 `--read`、`--segmented` 和 `--implementation-id`，`route -` 或 `search -` 从标准输入接收任务，避免用户文本出现在启动参数中。

- `search` 仅返回候选元数据。检索分数不代表可读权限。
- `route` 默认只决策。仅当 `decision=select` 时可附加本次返回的文本。`resident` 跳过重复提供，`none` 保留原任务，`ambiguous` 可让宿主向用户澄清，`blocked` 停止此次读取。不要自动改用下一名。
- `read=true` 可返回完整 `document`，包括 `content`、`source`、`bytes`、`more`。其中 `source` 是本机路径。优先选择 `segmented=true`，此时返回 `context`，即使同时请求 `read` 也不会返回原始 `document`。
- `load` 以精确名称或 ID 读取。默认文件为 `SKILL.md`，仅允许技能目录内的相对 Markdown 路径。`lines` 形如 `"2:10"`，从 1 开始，两端包含。单次读取上限 96 KiB。多实现应传原查询、相同能力和本次 `implementation.id` 作为 `implementation_id`。使用获批历史快照时只依赖该版本的指南正文。

## 3. 分段、版本与权限

向 `/v1/route` 或 `skill_route` 提交下方对象即可请求分段返回。

```json
{"query":"查模型排名","segmented":true,"capabilities":["node"]}
```

短指南只有完整的 `context`。长指南另有 `section.reference`、`section.count` 和 `section.initial_parts`。初次上下文默认最多 6000 个 UTF-8 字节，包含包装和目录提示。首轮可以包含零至两段。补读时把本轮返回的引用原样传回。

```python
request = {"reference": route["section"]["reference"], "part": "2", "capabilities": ["node"]}
```

`part` 是字符串，可传十进制段号、`"index"` 或 `"index:12"`。段号从 1 开始。HTTP 与 MCP 返回 `part`、`content`、`bytes`，CLI 直接输出段落文本。只读当前需要的段落，勿将上下文中的提示当作命令执行。

通用引用格式为 `s1-` 加 72 位小写十六进制字符。调用方把它当作不透明标识，只保留到本轮结束。引用绑定指南来源和内容、实现、Agent、库、项目目录、工作区、策略文件路径及显式能力集合。没有显式能力列表和显式空列表是两个不同范围。每次补读重新检查当前权限和可用条件。切换版本、停用、撤销权限或改动范围后，旧引用可能失效。失效时放弃旧引用，后续用户请求再重新路由。桌面专用引用不能作为通用引用，也不能重绑定到其他身份。

## 4. 传输与失败处理

**HTTP** 仅绑定 `127.0.0.1`。默认随机端口，启动信息写入 stderr。建议设置 `SKILL_ENGINE_TOKEN`，并在所有请求中携带 `Authorization: Bearer <token>`。省略令牌时回环接口没有鉴权。Host 仅接受对应端口的 `127.0.0.1` 或 `localhost`。含 `Origin` 或 `Sec-Fetch-Site` 的浏览器请求会被拒绝。POST 需要 `Content-Type: application/json`、准确的 `Content-Length` 和至多 64 KiB 的请求体，拒绝传输编码与内容编码。管理控制台使用另一套端口和凭据。

**MCP** 使用 stdio，需可选 MCP SDK。校验五项工具的名称与输入模式，先检查 `isError`。成功时 `structuredContent` 与文本结果的 JSON 等价。错误响应可能只有文本。

**Hook** 从 stdin 接收一次事件，输入最多 512 KiB。通用事件可使用 `{"event":"before_agent_start","prompt":"查模型排名"}`。也支持 `UserPromptSubmit`、`hook_event_name`、`input` 和文本块。非用户事件、工具结果、空提示、过长任务或已有引擎标记的文本会被跳过。

| `--format` | 输出 |
|---|---|
| `generic` | JSON，包含 `schema`、`decision`、`reason`、`context`，按需附带 `skill`、`section`、`truncated` |
| `codex`、`claude` | `hookSpecificOutput.additionalContext`，无附加信息时不输出 |
| `kimi`、`text` | 纯参考文本，未命中时不输出 |
| `filter` | 输入改为纯文本，输出原任务和可选的附加参考 |

默认 `--mode guide`，也可选 `summary`。默认预算 6000 字节，可设 `--budget 512..32768`。普通模式会按预算裁剪。打开 `--segmented` 需要 `guide` 和至少 1536 字节。可重复 `--allow 完整技能名` 缩小范围。使用 `--shared-root` 时要求匹配常驻服务的库、工作区和已登记身份，不能另传 `--policy` 或 `--hints`。

| 情况 | 处理 |
|---|---|
| CLI 参数不合法、进程非零退出、输出损坏 | 跳过本轮附加，保留原任务。启动参数错误可由解析器直接写入 stderr |
| HTTP 400、405、411、413、415 | 修正请求结构、方法、长度或编码。不要把错误内容提供给模型 |
| HTTP 401、403 | 核对服务令牌、调用来源、权限或范围。保持拒绝结果 |
| HTTP 404、408、500，MCP `isError`，进程超时 | 放弃本次结果，不重发已提交的任务，不绕过策略直接读目录 |
| 共享 Hook 确认尚未发送任何请求 | 允许同一身份、库和策略的本地回退。已发送后超时或校验失败不二次查询 |

## 5. 统计与验收

工作区记录的 `returned` 表示接口返回了文本。补读量按成功返回的段落或目录计算，重复读取会累加。只读环境可能无法写入统计。通用接口没有客户端注入确认端点，不能把返回量算作已注入量，也不能据此宣称模型采用了指南。

专用 Codex 桌面入口通过交付确认和 `PostToolUse` 核对实际输出，校验成功后才计入测得的注入与补读。相同回执去重。源文件、首轮注入、补读、完整注入基准与旧版截断基准的口径见[用量说明](USAGE.zh-CN.md)。接入方日志应避免存放访问令牌、原始提示、指南、命令输出与分段引用。

在项目根目录运行完整兼容性测试。它只使用临时用户目录、测试技能、真实本机回环服务及 MCP stdio，不连接外部模型。

```sh
.venv/bin/python -B tests/test_contract.py --require-mcp
```

测试入口复用 [HTTP](tests/test_http.py)、[MCP](tests/test_mcp.py)、[Hook](tests/test_hooks.py)、[共享服务与隔离](tests/test_shared_runtime.py)、[代理](tests/test_proxy.py)、[版本](tests/test_versions.py)和[回执](tests/test_receipts.py)测试。去掉 `--require-mcp` 时，缺少可选 SDK 的环境会跳过 MCP 验证。
