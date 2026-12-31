"""Paired Hook benchmark. Uses disposable workspaces and the real read-only library."""
import argparse
from contextlib import contextmanager
import json
import math
import re
import os
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skill_engine.workspace import Workspace
from skill_engine.local_ipc import endpoint, health

CASES = [
    ("独立检出", "当前 Git 仓库的 main 分支有未提交修改，我想把已有的 fix/rounding 分支单独检出到旁边的 ../rounding 目录同时开发，不动当前改动。请给我两条关键命令和一个注意事项，只写做法，不运行命令。", "using-git-worktrees"),
    ("事实核查", "网传“2024 年 2 月只有 28 天”。帮我核实这句话，只根据公历闰年规则判断，用两句话回复。", "fact-checker"),
    ("模型状态", "我想判断 Codex 最近稳不稳、有没有集体降智，应该看哪些指标，才能区分服务故障和模型质量下降？只给三条判断方法，不需要查询实时数据。", "modeldial"),
    ("翻译", "把“明天十点开会，请提前五分钟到场”翻译成英语，只给译文。", None),
    ("技术面试", "请扮演 AI 应用工程师岗位的面试官，围绕图书检索助手这个示例项目向候选人提问。这轮只问第一题，不要提示答案。", "demo-mock-interview"),
]


def copy_checkout(src, target):
    target.mkdir()
    for name in ["engine", "codex-desktop", "desktop_entry.py", "desktop_service.py"]:
        if (src / name).is_file():
            shutil.copy2(src / name, target / name)
    shutil.copytree(src / "skill_engine", target / "skill_engine")
    for name in [".venv", ".models", ".cache"]:
        (target / name).symlink_to(ROOT / name)
    work = Workspace(target / ".console")
    work.register("codex")
    work.change("codex", 0, changes={name: "on_demand" for _, _, name in CASES if name})
    return work


def invoke(root, prompt):
    envelope = json.dumps(dict(prompt=prompt, hook_event_name="UserPromptSubmit", transcript_path="test"))
    env = dict(os.environ, CODEX_INTERNAL_ORIGINATOR_OVERRIDE="Codex Desktop")
    started = time.perf_counter()
    output = subprocess.check_output([root / "codex-desktop"], input=envelope, text=True,
                                     cwd=root, timeout=10, env=env)
    ms = round((time.perf_counter()-started)*1000, 3)
    return output, ms


@contextmanager
def live(root):
    child = subprocess.Popen([root/".venv/bin/python", "-I", "-B", root/"desktop_service.py", "run"])
    try:
        for _ in range(150):
            if health(root):
                break
            if child.poll() is not None:
                raise RuntimeError("server exited")
            time.sleep(.1)
        assert health(root)["pid"] == child.pid
        yield child.pid
    finally:
        child.terminate()
        child.wait(timeout=5)
        address = endpoint(root)
        address.unlink(missing_ok=True)
        address.with_suffix(".lock").unlink(missing_ok=True)


def comparable(text, directory):
    # Path and route nonce vary, all selected text and the pinned reference must match.
    text = text.replace(str(directory / "engine"), "<engine>")
    return re.sub(r"(<engine> section [a-f0-9]{40})[a-f0-9]{24} N", r"\1 N", text)


def benchmark(base, baseline, repeats):
    cold, warm = base/"cold", base/"warm"
    old = copy_checkout(baseline, cold)
    new = copy_checkout(ROOT, warm)
    rows = []
    with live(warm) as pid:
        for n in range(repeats):
            for name, query, want in CASES:
                order = (cold,warm) if (len(rows)%2==0) else (warm,cold)
                output = {path:invoke(path, query) for path in order}
                text, elapsed = output[cold]
                # Continuation commands are bound to their own checkout.
                assert comparable(text, cold) == comparable(output[warm][0], warm), name
                assert (f'skill="{want}"' in json.loads(text)["hookSpecificOutput"]["additionalContext"] if want else not text), name
                rows.append(dict(task=name, cold=elapsed, warm=output[warm][1]))
        status = health(warm)
        assert status["pid"] == pid and status["errors"] == 0
        assert status["requests"] == len(rows) and status["injected"] == repeats*4
        assert old.events.page()["total"] == new.events.page()["total"] == len(rows)
        assert new.events.stats()["usage"]["count"] == repeats*4
        # Live pause, restoration, and per-skill rule updates require no model reload.
        new.change("codex", 1, enabled=False)
        assert not invoke(warm, CASES[0][1])[0]
        assert new.events.page()["items"][0]["reason"] == "agent_paused"
        new.change("codex", 2, enabled=True, changes={CASES[0][2]:"disabled"})
        assert not invoke(warm, CASES[0][1])[0]
        new.change("codex", 3, changes={CASES[0][2]:"on_demand"})
        expected = invoke(warm, CASES[0][1])[0]
        assert expected and health(warm)["pid"] == pid
    actual, fail_ms = invoke(warm, CASES[0][1])
    assert comparable(actual, warm) == comparable(expected, warm)
    assert new.events.page()["total"] == len(rows)+4
    assert new.events.stats()["usage"]["count"] == repeats*4+2
    report = dict(rows=rows, fallback_ms=fail_ms, warm_status=status)
    for kind in ("cold","warm"):
        values = sorted(r[kind] for r in rows)
        report[kind] = dict(median=median(values), p95=values[math.ceil(.95*len(values))-1],
                            mean=round(sum(values)/len(values),3))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline",type=Path,default=ROOT)
    parser.add_argument("--repeats",type=int,default=6)
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory() as d:
        print(json.dumps(benchmark(Path(d),opts.baseline.resolve(),opts.repeats),ensure_ascii=False,indent=2))
