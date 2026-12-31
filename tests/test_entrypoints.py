"""Public options work on both the native wrapper and the installed CLI."""

from pathlib import Path
import unittest

from skill_engine.cli import parser


class Entrypoints(unittest.TestCase):
    def test_optional_shared_and_section_switches(self):
        p = parser()
        self.assertTrue(p.parse_args(["route", "demo", "--segmented"]).segmented)
        for action in ["hook", "connect"]:
            self.assertEqual(
                p.parse_args([action, "--shared-root", "/tmp/r", "--segmented"]).shared_root, Path("/tmp/r")
            )
        self.assertEqual(p.parse_args(["section", "s1-demo", "3", "--agent", "pi"]).agent, "pi")

    def test_maintenance_is_opt_in(self):
        p = parser()
        self.assertFalse(getattr(p.parse_args(["doctor"]), "lifecycle", False))
        self.assertTrue(p.parse_args(["install", "--home", "/tmp/demo"]).lifecycle)
