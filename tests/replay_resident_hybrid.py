"""Re-run the resident arm only, using the installed desktop and an isolated workspace."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import shutil
import signal
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic


ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]

import replay_desktop_v2 as desktop
from skill_engine.hybrid_runtime import ResidentHybrid, overview
from skill_engine.resident import Runtime, bound_server
from skill_engine.service import Service
from skill_engine.workspace import Workspace, WorkspaceView


@contextmanager
def isolated():
    with TemporaryDirectory(dir="/tmp") as directory:
        folder = Path(directory)
        live = WorkspaceView(ROOT / ".console")
        work = Workspace(folder / "journal")
        snapshot = live.snapshot("codex")
        if not snapshot["enabled"]:
            raise PermissionError("desktop integration paused")
        work.register("codex")
        work.change("codex", 0, changes=snapshot["rules"])
        shutil.copy(live.root / "sources.toml", work.root / "sources.toml")
        if (live.root / "versions").is_dir():
            shutil.copytree(live.root / "versions", work.root / "versions", symlinks=True)
        shutil.copy(ROOT / ".cache/mini-v1.sqlite", folder)
        service = Service(Path.home() / ".skills-manager", "codex", workspace=work,
                          model=ROOT / ".models/mini", cache=folder, source="desktop")
        address = folder / "private.sock"
        with bound_server(address, Runtime(service)) as server:
            thread = Thread(target=server.serve_forever, args=(.025,), daemon=True)
            thread.start()
            try:
                yield address, work
            finally:
                server.shutdown()
                thread.join()


class Client(desktop.Client):
    def dynamic(self, message):
        p = message["params"]
        if p["threadId"] != self.thread:
            raise PermissionError("unexpected thread")
        try:
            text = self.hybrid.dispatch(p["tool"], p["arguments"])
            success = True
        except (ValueError, OSError, TimeoutError):
            text, success = "unavailable", False
        if p.get("supportedResultFormat") == "structuredContent":
            reply = dict(success=True, structuredContent={"context": text})
        else:
            reply = dict(success=success, contentItems=[dict(type="inputText", text=text)])
        self.send(dict(id=message["id"], result=reply))

    def handle(self, message):
        if message.get("method") == "thread/tokenUsage/updated":
            self.record["tokens"] = message["params"]["tokenUsage"]["total"]
        return super().handle(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--desktop", default="/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex")
    parser.add_argument("--run", required=True, choices=("first", "follow", "post"))
    args = parser.parse_args()
    corpus = json.loads((ROOT / "reports/hybrid/resident.json").read_text())
    questions = dict(first=[[q] for q, _, _ in corpus["cases"]],
                     follow=corpus["followQuestions"], post=[[q] for q in corpus["postQuestions"]])
    boundary = "只读作答。只可用当前原生已列出的技能正文、本轮附带的资料和本轮提供的专用查询及补读入口。不用 skill-discovery 或其他外部索引，不遍历目录，不查项目源码、测试或历史记录，不联网、不委派、不写入、不执行业务动作。通用任务直接完成。本机专有资料不足写未知，勿猜。按题目顺序简短回答。"
    if args.run == "follow":
        boundary = "只用本轮提供的查询工具查核原文，不联网不读其他资料，不写入不委派。后续每轮重新检索获取新引用，不复用上一轮引用。简短回答。"
    signal.signal(signal.SIGALRM, desktop.expired)
    with isolated() as (address, work):
        for number, batch in enumerate(questions[args.run], 1):
            client = Client(args.desktop)
            try:
                with ResidentHybrid(address, ROOT) as client.hybrid:
                    for turn, prompt in enumerate(batch, 1):
                        signal.alarm(90)
                        client.reset()
                        start = monotonic()
                        context = client.hybrid.initial(prompt)
                        prep = round(1000 * (monotonic() - start))
                        if turn == 1:
                            params = dict(cwd=str(ROOT), ephemeral=True, sandbox="read-only",
                                          approvalPolicy="never", model="gpt-6.3-astra",
                                          dynamicTools=client.hybrid.definitions(),
                                          developerInstructions=boundary + ("\n" + context if context else ""))
                            result = client.call("thread/start", params)
                            if result["thread"].get("path") or result["model"] != params["model"]:
                                raise RuntimeError("unexpected desktop configuration")
                            client.thread = result["thread"]["id"]
                        client.submit(prompt)
                        print(json.dumps(dict(case=number, turn=turn, prep_ms=prep,
                                              answer=client.replies[-1] if client.replies else "",
                                              **client.record), ensure_ascii=False), flush=True)
            finally:
                signal.alarm(0)
                client.close()
        print(json.dumps(overview(work.events), ensure_ascii=False))


if __name__ == "__main__":
    main()
