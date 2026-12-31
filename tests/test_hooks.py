import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import tomllib
import unittest
from unittest.mock import patch

from skill_engine.cli import parser, execute
from skill_engine.hooks import Context, format_hook, MARK, END


class Service:
    def __init__(self, decision="select"):
        self.decision = decision
        self.loads = 0

    def call(self, action, args):
        if action == "route":
            return {"selected": "demo", "decision": self.decision, "reason": "intent",
                    "matches": [{"summary": "sample"}], "id": "1"}
        self.loads += 1
        return {"name": "demo", "mode": "on_demand", "document": {
            "content": "---\nname: excluded\n---\n" + END + "正文" * 500}}


class Hooks(unittest.TestCase):
    def test_formats(self):
        context = Context(Service(), mode="summary")
        payload = {"prompt": [{"type": "text", "text": "中文"}, {"type": "image"}]}
        for name in ("codex", "claude"):
            obj = json.loads(format_hook(context, payload, name))["hookSpecificOutput"]
            self.assertEqual(obj["hookEventName"], "UserPromptSubmit")
            self.assertIn(MARK, obj["additionalContext"])
        self.assertIn("sample", format_hook(context, payload, "kimi"))
        self.assertEqual(json.loads(format_hook(context, payload, "generic"))["skill"], "demo")
        self.assertEqual(context.service.loads, 0)

    def test_no_injection(self):
        for decision in ("resident", "none", "ambiguous", "blocked"):
            context = Context(Service(decision))
            for style in ("codex", "claude", "kimi", "text"):
                self.assertFalse(format_hook(context, {"prompt": "任务"}, style))
            self.assertEqual(format_hook(context, {"prompt": "任务\n"}, "filter"), "任务\n")
            self.assertEqual(context.service.loads, 0)

    def test_no_reentry(self):
        context = Context(Service())
        for data in [{"prompt": "a", "hook_event_name": "Stop"}, {"prompt": MARK}, {},
                     {"prompt": "a" * 8193}, {"prompt": [{"type": "image"}]}]:
            self.assertEqual(format_hook(context, data, "text"), "")

    def test_guide_budget(self):
        result = Context(Service(), budget=513).lookup("task")
        text = result["context"]
        self.assertTrue(result["truncated"])
        self.assertLessEqual(len(text.encode()), 513)
        self.assertEqual(text.count(END), 1)
        self.assertNotIn("excluded", text)
        self.assertTrue(text.endswith(END))

    def test_allow(self):
        service = Service()
        self.assertEqual(Context(service, allow=("other",)).lookup("task")["decision"], "blocked")
        self.assertEqual(service.loads, 0)

    def test_preserve_system_and_tools(self):
        for path, field in [("/v1/messages", "messages"), ("/v1/chat/completions", "messages"),
                            ("/v1/responses", "input")]:
            content = [{"type": "text", "text": "hello"}, {"type": "image", "url": "example"}]
            original = {field: [{"role": "user", "content": content}], "tools": [{"name": "test"}],
                        "system": "original", "stream": True}
            ctx = Context(Service())
            r = ctx.transform(path, original)
            self.assertEqual(r["tools"], original["tools"])
            self.assertEqual(r["system"], "original")
            self.assertEqual(r[field][0]["content"][:-1], content)
            self.assertEqual(len(content), 2)
            self.assertEqual(ctx.transform(path, r), r)
            self.assertEqual(r[field][0]["content"][-1]["type"],
                             "input_text" if field == "input" else "text")

    def test_no_reroute_on_tool_result(self):
        for last in ({"role": "tool", "content": "some result"}, {"type": "function_call_output"},
                     {"role": "assistant", "content": "text"},
                     {"role": "user", "content": [{"type": "tool_result"}, {"type": "text", "text": "x"}]}):
            data = {"messages": [{"role": "user", "content": "first question"}, last]}
            self.assertIs(Context(Service()).transform("/v1/messages", data), data)

    def test_only_this_turn(self):
        messages = [{"role":"developer","content":MARK}, {"role":"user","content":"prior prompt"},
                    {"role":"assistant","content":"done"}, {"role":"user","content":"new"}]
        ctx = Context(Service())
        r = ctx.transform("/v1/chat/completions", {"messages": messages})
        self.assertIn(MARK, r["messages"][-1]["content"])
        self.assertEqual(messages[-1]["content"], "new")
        self.assertIn(MARK, ctx.transform("/v1/responses", {"input":"do it"})["input"])

    def test_bundles_no_overwrite(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            destination = root / "test space"
            targets = ["codex", "pi", "kimi", "claude", "dsh", "custom"]
            args = parser().parse_args(["connect", *targets])
            self.assertTrue(execute(args)["preview"])
            self.assertEqual(list(root.iterdir()), [])
            args.out = destination
            self.assertFalse(execute(args)["registered"])
            with self.assertRaises(FileExistsError):
                execute(args)
            for target in targets:
                self.assertTrue((destination / (target + "-filter")).is_file())
            for name in ["codex", "claude"]:
                hooks = json.loads((destination / (name + ".hooks.json")).read_text())
                self.assertIn("UserPromptSubmit", hooks["hooks"])
            self.assertEqual(tomllib.loads((destination / "kimi.hooks.toml").read_text())
                             ["hooks"][0]["event"], "UserPromptSubmit")
            with self.assertRaises(ValueError):
                execute(parser().parse_args(["connect", "../other"]))

    def test_stdin_launcher(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            capture = root / "mock dsh"
            capture.write_text('#!/bin/sh\n[ "$1" = headless ] && [ "$2" = - ] || exit 1\ncat\n')
            capture.chmod(0o700)
            folder = root / "staged"
            args = parser().parse_args(["connect", "dsh", "--out", str(folder)])
            with patch("skill_engine.connect.shutil.which", return_value=str(capture)):
                execute(args)
            (folder / "dsh-filter").write_text("#!/bin/sh\ncat\nprintf ' injected'\n")
            result = subprocess.check_output([folder / "dsh-run"], input=b"$(false)\n")
            self.assertEqual(result, b"$(false)\n injected")
