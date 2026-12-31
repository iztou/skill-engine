# 自研 Agent 通过 HTTP 协作选读

[English](COOPERATIVE.md) · **简体中文** · [技术文档](../../README.zh-CN.md#技术文档)

把 [cooperative.py](cooperative.py) 复制到宿主。客户端只依赖 Python 3.11+ 标准库。每条新用户消息开一个 `with agent.turn(message, trial) as context`，工具调用也要在这个范围内结束。只把非空的 `context` 放到本轮低优先级参考区，保留原消息。

宿主没有可调用的补读工具时，省略 `trial`。明确的任务仍可获得正文，不确定的任务会跳过。同一条消息里两类任务可以并存。

## 运行一次完整示例

从源码根目录执行整段命令。它在临时目录创建两个演示技能，在随机回环端口启动 v2 服务，结束时停止服务并清理目录。这里假设宿主已知样品是箔材，所以明确选择 `foil-check`。演示不调用模型。

```sh
python3 -B - <<'PY'
from pathlib import Path
import re, secrets, subprocess, sys, tempfile
from examples.custom_agent.cooperative import Agent

tools = {}

def trial(choose, decline, sample):
    tools.update(skill_choose=choose, skill_decline=decline)
    return tools["skill_choose"](sample, "start") == "ready"

with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp).resolve()
    (home / "skill-engine.json").write_text(
        '{"type":"directory","schema":1,"library":"skills","workspace":"workspace"}')
    for name, body in [("coating-check", "检查涂层。"), ("foil-check", "核对箔材厚度。")]:
        folder = home / "skills" / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(f"---\nname: {name}\n---\n{body}", encoding="utf-8")

    token = secrets.token_urlsafe(32)
    cmd = [sys.executable, "-B", "-m", "skill_engine", "http", "--cooperative",
           "--home", home, "--workspace", home / "workspace", "--agent", "sample"]
    env = {"HOME": str(home), "SKILL_ENGINE_TOKEN": token}
    with subprocess.Popen(cmd, env=env, stderr=subprocess.PIPE, text=True) as server:
        try:
            banner = server.stderr.readline()
            address = re.search(r"127[.]0[.]0[.]1:(\d+)", banner)
            if not address:
                raise RuntimeError("本地服务未启动")
            agent = Agent(int(address[1]), "sample", token=token)
            message = {"role": "user", "content": "Select coating-check or foil-check."}
            with agent.turn(message) as text:
                assert not text
            with agent.turn(message, trial) as text:
                assert "核对箔材厚度" not in text
                ref = re.search(r"- foil-check: .*\n  skill_choose (c2-[0-9a-f]{48}) start", text)[1]
                guide = tools["skill_choose"](ref, "start")
                assert "核对箔材厚度" in guide
            assert not tools["skill_choose"](ref, "index")
            print("试读、选择和回调失效检查通过")
        finally:
            server.terminate()
PY
```

## 接到宿主

把演示的 `tools` 字典换成宿主实际的本轮工具注册和分发接口。由宿主调用 `trial(choose, decline, sample)` 中注册的 `skill_choose(sample, "start")`。试读使用一次性 `p2-` 样本，客户端在收到 `q2-` 凭据且 `trial` 返回 `True` 后，才将凭据交给 `/v2/offer`。回调只看到 `ready`。不要把样本、凭据、令牌或请求日志放进模型上下文。试读失败或工具未知时，本轮按无补读能力处理。

模型只需看本轮参考文本和两个工具。对同一组候选至多选一个。用 `skill_choose(reference, "start")` 选读，或在选择前用 `skill_decline(reference)` 放弃整组。长指南可用同一引用补读 `"index"`、`"index:12"` 或 `"3"`。只接受当前任务组下发的 `c2-` 引用。退出 `with` 后旧回调失效，宿主应移除工具。首轮参考合计最多 6,000 个 UTF-8 字节，之后每次最多 6,000，本轮所有任务共享 12,000 个补读字节。

服务端应使用专用的 `SKILL_ENGINE_TOKEN`。客户端连接固定的 `127.0.0.1`，默认每次网络操作超时 2 秒。`agent.alive()` 仅检查活性。`/health` 无法核验身份，客户端在发送消息后才可核对 `offer` 返回的 `agent` 字段。只向宿主可信的本地端口发送消息。失联、权限变化或引用失效时继续原任务。HTTP 返回正文只说明宿主收到了内容，不能据此推断模型已读。

只需把明确匹配的指南交给宿主时，可从[单文件 HTTP 适配器](README.zh-CN.md)开始。
