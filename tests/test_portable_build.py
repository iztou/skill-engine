"""The offline installer and the release builder must be safe in an unrelated cwd."""

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.project = self.base / "fixture"
        shutil.copytree(
            ROOT / "skill_engine", self.project / "skill_engine", ignore=shutil.ignore_patterns("__pycache__")
        )
        for file in ("build_zipapp.py", "pyproject.toml", "README.md", "setup.sh", "skill-engine.py"):
            shutil.copy(ROOT / file, self.project / file)
        self.notices = {
            "LICENSE": b"Project license\n",
            "THIRD_PARTY_NOTICES.md": b"Notices\n",
            "THIRD_PARTY_NOTICES.zh-CN.md": "第三方声明\n".encode(),
        }
        for name, body in self.notices.items():
            (self.project / name).write_bytes(body)
        self.env = dict(
            HOME=str(self.base),
            CODEX_HOME=str(self.base / ".codex"),
            PATH=os.environ["PATH"],
            PYTHONDONTWRITEBYTECODE="1",
        )

    def build(self, folder, success=True):
        result = subprocess.run(
            [sys.executable, "-B", self.project / "build_zipapp.py", "--out-dir", folder],
            env=self.env,
            cwd=self.base,
            text=True,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return self.base / folder / "skill-engine.pyz"

    def test_zipapp_only_contains_the_package_and_uses_stable_bytes(self):
        package = self.project / "skill_engine"
        (package / "web/.private.js").write_text("local-secret")
        (package / "web/old-config.toml").write_text("local-secret")
        (package / "web/.DS_Store").write_text("local-secret")
        (package / "rules").mkdir(exist_ok=True)
        (package / "rules/demo.json").write_text("{}")
        (self.project / ".console").mkdir()
        (self.project / ".console/sources.toml").write_text("local-secret")
        first = self.build("first")
        os.utime(package / "cli.py", (1600000000, 1600000000))
        second = self.build("second")
        self.assertEqual(first.read_bytes(), second.read_bytes())
        with zipfile.ZipFile(first) as bundle:
            self.assertIn("skill_engine/rules/demo.json", bundle.namelist())
            self.assertIn("skill_engine/web/index.html", bundle.namelist())
            self.assertNotIn(b"local-secret", b"".join(bundle.read(n) for n in bundle.namelist()))
            self.assertTrue(self.notices.keys() <= set(bundle.namelist()))
            for name, body in self.notices.items():
                self.assertEqual(bundle.read(name), body)

    def test_missing_or_linked_notice_cannot_replace_a_release(self):
        original = self.build("dist").read_bytes()
        notice = self.project / "THIRD_PARTY_NOTICES.md"
        notice.unlink()
        self.assertEqual(self.build("dist", success=False).read_bytes(), original)
        notice.symlink_to(self.project / "README.md")
        self.assertEqual(self.build("dist", success=False).read_bytes(), original)

    def test_zipapp_rejects_local_links_without_overwriting_previous_build(self):
        original = self.build("dist").read_bytes()
        (self.project / "skill_engine/web/private.js").symlink_to(self.project / "README.md")
        path = self.build("dist", success=False)
        self.assertEqual(path.read_bytes(), original)

    def test_setup_standalone_is_offline_and_preserves_cwd(self):
        # Guard against ever invoking the legacy downloader in this test.
        (self.project / "fetch_model.py").write_text("raise AssertionError('unexpected download')")
        bin_dir = self.base / "bin"
        bin_dir.mkdir()
        wrapper = bin_dir / "python3"
        wrapper.write_text("#!/bin/sh\nexec " + shlex.quote(sys.executable) + ' "$@"\n')
        wrapper.chmod(0o700)
        result = subprocess.run(
            ["/bin/sh", self.project / "setup.sh", "--standalone", "--home", "local home"],
            cwd=self.base,
            text=True,
            env={**self.env, "PATH": str(bin_dir) + ":/usr/bin:/bin"},
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Path(json.loads(result.stdout)["home"]), self.base / "local home")
        with zipfile.ZipFile(self.base / "local home/skill-engine.pyz") as bundle:
            self.assertTrue(self.notices.keys() <= set(bundle.namelist()))
            for name, body in self.notices.items():
                self.assertEqual(bundle.read(name), body)
        self.assertFalse((self.project / ".venv").exists())
        self.assertFalse((self.base / ".skills-manager").exists())
