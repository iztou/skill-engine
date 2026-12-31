# 自动接入和模型代理

[English](INTEGRATION.md) · **简体中文** · [技术文档](README.zh-CN.md#技术文档)

先选一份库并限制访问范围。下文中的 `./engine` 需要在源码根目录完成可选语义安装，默认读取本机 Skills Manager。如果使用独立安装，请按 [README](README.zh-CN.md#离线体验) 准备 `SE_HOME` 和 `SE_APP`。启动器引用本机绝对路径，换机后需要重新生成。

## HTTP 与 MCP

[最小接入示例](examples/custom_agent/README.zh-CN.md)展示了临时令牌、能力探测、加载、分段补读和退出。已经完成离线体验时，可在同一终端启动服务。

```sh
export SKILL_ENGINE_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
python3 "$SE_APP" http --agent sample --port 9317
```

本机服务绑定 `127.0.0.1`。使用受信任的方式让客户端获得同一令牌，访问 `/v1/` 时设置 Bearer 认证。按 Ctrl+C 停止后执行 `unset SKILL_ENGINE_TOKEN`。未配置令牌时 HTTP 不校验此凭据。独立控制台会另外生成自己的访问令牌。

MCP 使用标准输入输出，需要 Python 环境安装 MCP SDK。可选语义环境已包含它。用 `.venv/bin/python "$SE_APP" mcp --agent sample` 连接上面的独立库，或参考 [MCP 配置示例](examples/mcp.json) 为已有中央库配置源码入口。替换示例绝对路径，在需要的宿主中自行登记。具体操作和参数见[接口契约](CONTRACT.zh-CN.md)。

## 选择入口

- 只想看看会送给模型什么内容，使用 `hook`。它不调用模型。
- 在独立会话里自动检索，使用 `connect` 生成的启动器。只影响通过这个入口发出的任务。
- 自研客户端可以在发送前调用 `hook` 或将模型请求交给 `proxy`。每条链路建议使用一个接入点。
- 无法运行外部命令、加载扩展或指定请求端点的封闭客户端，不能通过这个项目强制自动检索。

## 通用 Hook

```sh
printf '%s' '{"prompt":"帮我写一封给客户致歉的邮件"}' | ./engine hook --agent generic
printf '%s' '{"prompt":"查模型排名"}' | ./engine hook --format codex
printf '%s' '{"prompt":"查模型排名"}' | ./engine hook --format codex --policy examples/pilot.toml
printf '%s' '帮我写一封给客户致歉的邮件' | ./engine hook --format filter
```

| --format | 输入 | 输出 |
|---|---|---|
| generic | JSON 对象，prompt 为字符串或 text/input_text 分块 | schema、decision、reason、context，命中时有 skill 和 truncated |
| codex、claude | UserPromptSubmit JSON | hookSpecificOutput.additionalContext，无注入时 stdout 为空 |
| kimi、text | JSON 事件 | 仅输出参考内容，无注入时 stdout 为空 |
| filter | stdin 纯文本 | 原文，命中后追加参考内容 |

事件名可省略。提供时仅接受 UserPromptSubmit 和 before_agent_start。显式指定 `--agent` 优先，否则 codex、claude、kimi 格式默认使用各自身份，其余为 generic。命令行输入最大 512 KiB，任务超过 8192 字符或未命中时不注入。索引或正文查询失败时跳过并输出不含用户文本的 stderr 提示。无效 JSON、模型校验或启动配置错误会以非零状态退出。

仅 select 可注入。默认 Hook 为 `--mode guide`，去掉 SKILL.md 的 YAML 头并标出引用边界。默认 6000 字节包含边界，超出部分截断，`--budget` 允许 512 至 32768。使用 `--mode summary` 仅发送元数据摘要。可多次使用 `--allow 完整技能名` 限制发送范围。留空时允许该身份下所有可按需读取的技能。不会沿用上一任务的候选，也不会执行技能代码。

## 自动识别和隔离启动

```sh
./engine connect
private_dir="$(mktemp -d)"
./engine connect --out "$private_dir/my-adapters"
./engine connect codex --policy examples/pilot.toml --budget 12000 --out "$private_dir/codex-pilot"
./engine connect my-agent --out "$private_dir/custom-adapter"
```

第一条按 PATH 查找可执行文件，只输出预览。显式指定客户端名称可以准备其他环境的模板。`--out` 只能创建全新目录，已有目录会报错。只为检测到的客户端生成可执行会话或单次启动器。目录可单独移除，未使用启动器时不影响普通客户端。

| 客户端 | 生成的入口 | 作用范围 |
|---|---|---|
| Pi | pi-session、pi-extension.mjs | 启动 Pi 并通过 -e 注册 before_agent_start 扩展，接收用户发起的任务 |
| Codex | codex-run、codex.hooks.json | stdin 单次任务经检索后送到 codex exec。JSON 是可选的原生 Hook 片段，启用需审阅与信任 |
| Claude Code | claude-session、claude-run、claude.hooks.json | 经 --settings 传递会话 Hook，或经 stdin 调用一次 -p |
| Kimi Code | kimi.hooks.toml、kimi-filter | 可在隔离的 KIMI_CODE_HOME 中使用 TOML 片段，或仅过滤任务 |
| DeepSeek Harness | dsh-run、dsh-filter | 通过 dsh headless - 处理单次 stdin 任务 |
| 其他客户端 | 名称-filter | 读写标准输入输出，适用于接受文本任务的调用方 |

```sh
# 只在本机预览，以下命令都不会向模型发送内容
printf '%s' '查模型排名' | "$private_dir/my-adapters/codex-filter"
printf '%s' '查模型排名' | "$private_dir/codex-pilot/codex-filter"
```

真实启动示例为 `"$private_dir/my-adapters/pi-session"` 或 `printf '%s' '任务文本' | "$private_dir/my-adapters/dsh-run"`。启动后客户端按自己的设置使用模型、权限和计费。请先核对过滤器输出。原生扩展的上下文可能出现在客户端记录中。不要将生成的配置片段直接覆盖已有配置。若显式使用试点策略，三个试点是允许作为资料读取的用户级按需项，未修改原开关。

## 模型 API 代理

仅面向可显式指定服务地址的客户端。上游收到原有请求和新增参考内容，首次启用前请核对技能的共享范围。建议从摘要和白名单开始。

```sh
# 两个独立环境变量由本地密钥管理工具或父进程传入
# SKILL_ENGINE_PROXY_TOKEN 用于本机客户端，SKILL_ENGINE_UPSTREAM_KEY 用于上游
./engine proxy --agent generic --port 8713 --upstream https://provider.example/v1 \
  --allow email-drafter --mode summary
```

将示例地址替换为信任的上游。客户端使用 `http://127.0.0.1:8713/v1`，仅传本机令牌，用 Authorization Bearer 或 x-api-key 二选一。两个密钥必须不同，不放在配置示例、URL 或启动参数中。Ctrl+C 停止进程。默认随机选择本机端口并输出到 stderr。服务端默认只加摘要，显式 `--mode guide` 才使用正文。

| 允许的路径 | 处理方式 |
|---|---|
| GET /v1/models | 透传，不检索 |
| POST /v1/chat/completions | 读取最后一条 user 消息 |
| POST /v1/responses | 处理 input 字符串或末尾为 user 消息的 input 数组 |
| POST /v1/messages | 处理最后的用户文本，支持 ?beta=true |

只向原用户消息追加参考文本，不改 system、developer、历史任务、工具定义和图片。末尾为工具结果、当前输入已含上下文标记、无匹配、禁用、常驻、歧义或预算不足时跳过。代理无会话状态，同一未经标记的请求重试会重新计算。上游使用固定地址，外部地址要求 HTTPS，本机回环可用 HTTP。不跟随重定向。支持 SSE 按块转发，保留工具调用增量及上游错误状态。只接收带 Content-Length 的 application/json，最大 16 MiB。默认上游套接字超时 60 秒。没有 WebSocket、文件上传、任意查询参数或协议互转功能。

## 回放

```sh
.venv/bin/python -B tests/replay_gateway.py
.venv/bin/python -B tests/replay_codex.py
.venv/bin/python -B tests/replay_clients.py
```

这些测试均使用本机模拟上游和虚拟密钥。客户端测试需要对应 CLI，创建临时用户目录和配置。旧版代理回放依赖专用的试验库和指定策略，普通安装请优先运行 `python3 -B -m unittest discover -s tests -p test_proxy.py`。
