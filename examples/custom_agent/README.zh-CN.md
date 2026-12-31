# 给自研 Agent 接入本地技能

[English](README.md) · **简体中文** · [技术文档](../../README.zh-CN.md#技术文档)

复制 [adapter.py](adapter.py) 即可使用。示例只依赖 Python 3.11+ 标准库，通过回环 HTTP 连接引擎。它不会启动第三方客户端，也不向模型发送任何内容。

## 先在临时目录试一次

另开一个终端，进入源码根目录。服务端和客户端共用本次生成的访问令牌。示例指定端口 9317，若已占用请换一个空闲端口。

```sh
DEMO_HOME="$(mktemp -d)/engine"
export SKILL_ENGINE_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
python3 -B -m skill_engine install --home "$DEMO_HOME"
mkdir "$DEMO_HOME/skills/local-demo"
printf '%s\n' '---' 'name: local-demo' '---' '# 发布前核对' '先核对测试结果与版本号。' \
  > "$DEMO_HOME/skills/local-demo/SKILL.md"
python3 "$DEMO_HOME/skill-engine.pyz" http --agent sample --port 9317 &
DEMO_PID=$!
```

等终端显示服务已启动，再执行以下命令。第一次检查身份和能力，第二次读取示例。结束后仅停止刚才的演示进程。

```sh
python3 examples/custom_agent/adapter.py --port 9317 --agent sample --probe
printf %s local-demo | python3 examples/custom_agent/adapter.py --port 9317 --agent sample
kill "$DEMO_PID"
unset SKILL_ENGINE_TOKEN
```

预期 `available=true`，`host.section=true`。HTTP 将正文交还给客户端，`host.inject`、`host.auto_trigger`、`host.receipts` 均为 `false`。第二次输出的 `context` 包含「先核对测试结果与版本号」。长指南可追加 `--part index`，在这次查询内再读取一次目录。

## 接到宿主的发送前回调

把下面的 `before_model` 绑定到**新用户消息**事件。宿主传入两个本轮有效的回调，一个接收参考文本，另一个按名称注册可调用函数。能提供的操作由宿主决定。

```python
from adapter import Agent

client = Agent(9317, "sample")

def before_model(message, add_reference, add_tool=None):
    guide = client.before_message(message)
    if not guide.context:
        return
    if guide.read_part:
        if add_tool is None:
            return
        add_tool("skill_section", guide.read_part)
    add_reference(guide.context)
```

`message` 使用 `{"role": "user", "content": "查模型排名"}` 这样的结构。把参考内容附加到本轮独立的低优先级上下文，保留原用户消息。补读函数只接收字符串 `part`，例如 `"2"`、`"index"` 或 `"index:12"`。本轮结束即释放该函数。宿主不支持分段工具时，示例跳过不完整的长指南。

默认按固定名单探测宿主 PATH 和 Python 模块。宿主有沙箱或工具许可限制时，传入完整的实际能力集，如 `Agent(9317, "sample", capabilities=("node",))`。`capabilities=()` 表示没有声明可用工具。检测只看可见性，不运行程序，也不会授予执行权限。

服务不可用、身份不符、响应无效或技能被禁用时，宿主继续原任务。本文示例对每次提交先检查身份，再发送当前消息，单次网络操作的默认超时为 2 秒。生产接入前请核对[接口契约](../../CONTRACT.zh-CN.md)与数据流向。

如果宿主能让模型在多个候选之间选择，继续阅读[通过 HTTP 协作选读](COOPERATIVE.zh-CN.md)。
