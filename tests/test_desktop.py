from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from skill_engine.desktop import route_prompt
from desktop_entry import is_desktop


class DesktopHook(unittest.TestCase):
    def test_runtime_scope(self):
        # Supply both sides of the process lookup. A container's test runner
        # can have PID 1 as its parent, in which case no lookup is attempted.
        with (patch("desktop_entry.os.getppid", return_value=42),
              patch("desktop_entry.subprocess.check_output") as lookup):
            lookup.return_value = "1 /opt/homebrew/bin/codex"
            self.assertFalse(is_desktop())
            lookup.return_value = "1 /Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
            self.assertTrue(is_desktop())

    def test_runtime_scope_without_a_parent_uses_explicit_origin(self):
        with (patch("desktop_entry.os.getppid", return_value=1),
              patch("desktop_entry.subprocess.check_output") as lookup,
              patch.dict("desktop_entry.os.environ", {}, clear=True) as env):
            self.assertFalse(is_desktop())
            env["CODEX_INTERNAL_ORIGINATOR_OVERRIDE"] = "Codex Desktop"
            self.assertTrue(is_desktop())
            lookup.assert_not_called()

    def test_ephemeral_does_not_route(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            for value in (None, ""):
                self.assertIsNone(route_prompt(dict(hook_event_name="UserPromptSubmit",
                                   prompt="modeldial",transcript_path=value),root))
            self.assertFalse((root / ".console").exists())

    def test_single_request_includes_body(self):
        with TemporaryDirectory() as d, patch("skill_engine.desktop.Service") as svc:
            svc.return_value.call.return_value = dict(decision="select", selected="demo",
                document={"content":"---\nname: hidden\n---\nGuide body"})
            data = dict(hook_event_name="UserPromptSubmit",prompt="demo",transcript_path="never opened")
            extra = route_prompt(data,Path(d))["hookSpecificOutput"]["additionalContext"]
            svc.return_value.call.assert_called_once_with("route",dict(query="demo",limit=1,read=True))
            self.assertEqual(extra.count('skill="demo"'),1)
            self.assertIn('Guide body',extra)
            self.assertNotIn('name: hidden',extra)
            svc.return_value.call.return_value = {"decision":"blocked"}
            self.assertIsNone(route_prompt(data,Path(d)))

    def test_avoids_reinjection(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            self.assertIsNone(route_prompt(dict(hook_event_name="UserPromptSubmit",
                prompt='<skill-engine-context skill="demo">',transcript_path="test"),root))
            self.assertFalse((root / ".console").exists())

    def test_hybrid_connection_failure_keeps_cold_delivery_key(self):
        import io
        import json
        import sys
        import desktop_entry
        from skill_engine import local_ipc
        payload = dict(hook_event_name="UserPromptSubmit", session_id="test", turn_id="one",
                       transcript_path="unused", prompt="demo")
        with TemporaryDirectory() as d:
            root = Path(d)
            flag = root / ".console/codex-desktop/hybrid.enabled"
            flag.parent.mkdir(parents=True)
            flag.touch()
            with (patch.object(desktop_entry, "ROOT", root),
                  patch.object(desktop_entry, "is_desktop", return_value=True),
                  patch.object(sys, "path", sys.path.copy()),
                  patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps(payload).encode()))),
                  patch.dict(sys.modules, local_ipc=local_ipc),
                  patch.object(local_ipc, "exchange", side_effect=local_ipc.Offline()),
                  patch.object(local_ipc, "report_failure"),
                  patch("skill_engine.desktop.route_prompt", return_value=None) as cold):
                desktop_entry.main()
                cold.assert_called_once_with(payload, root, delivery=local_ipc.turn_key(payload))
