"""Check public examples and the privacy defaults of a fresh checkout."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]


class PublicRelease(unittest.TestCase):
    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_generated_exports_stay_out_of_the_commit_candidates(self):
        files = [
            "review.json", "my-adapters/run", ".env", ".env.local", ".env.production",
            "skill-engine-preferences.json", "skill-engine-governance.json",
            "backups/run.json", ".console/session.db", ".models/mini/model_quantized.onnx",
            ".engine-env/bin/python", ".cache/mini.sqlite", "dist/skill-engine.pyz",
            "reports/private/results.json", "local-adapters/client", ".venv/bin/python",
        ]
        public = [".env.example", ".gitignore", "skill_engine/rules/example.json",
                  "tests/quality/paired-v1.json", "examples/demo/skills/a/SKILL.md"]
        with TemporaryDirectory() as temp:
            repo = Path(temp)
            env = dict(HOME=temp, PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1")
            subprocess.run(["git", "init", "-q", "--template="], cwd=repo, env=env, check=True)
            for rel in files + public:
                target = repo / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.touch()
            shutil.copyfile(ROOT / ".gitignore", repo / ".gitignore")
            result = subprocess.check_output(
                ["git", "ls-files", "--others", "--exclude-standard", "-z"], cwd=repo, env=env,
            )
            self.assertCountEqual(result.decode().rstrip("\0").split("\0"), public)

    def test_local_documentation_links_resolve_inside_release(self):
        # Follow local, inline Markdown links in the published documentation.
        docs = list(ROOT.glob("*.md"))
        for name in ("examples", "tests/fixtures"):
            docs.extend((ROOT / name).rglob("*.md"))
        for doc in docs:
            text = doc.read_text(encoding="utf-8")
            for href in re.findall(r"\]\(([^\s)]+)\)", text):
                url = urlsplit(href)
                if url.scheme in {"http", "https", "mailto"} or not url.path:
                    continue
                with self.subTest(document=doc.relative_to(ROOT), href=href):
                    target = (doc.parent / unquote(url.path)).resolve()
                    self.assertTrue(target.is_relative_to(ROOT) and target.exists(), href)

    def test_bilingual_documentation_navigation(self):
        # Demo SKILL.md files and their references are inputs to the engine.
        guides = set(ROOT.glob("*.md"))
        for folder in ("examples/demo", "examples/custom_agent", "tests/fixtures"):
            guides.update((ROOT / folder).glob("*.md"))
        english = {p for p in guides if not p.name.endswith(".zh-CN.md")}
        pairs = {p: p.with_suffix(".zh-CN.md") for p in english}
        self.assertEqual(set(pairs.values()), guides - english)

        def links(doc):
            body = doc.read_text(encoding="utf-8")
            body = re.sub(r"^```.*?^```$", "", body, flags=re.MULTILINE | re.DOTALL)
            for href in re.findall(r"\]\(([^\s)]+)\)", body):
                url = urlsplit(href)
                if not url.scheme:
                    yield (doc.parent / unquote(url.path)).resolve() if url.path else doc, unquote(url.fragment)

        # These guides use unique ATX headings. Strip punctuation as GitHub does.
        sections = {}
        for doc in guides:
            titles = re.findall(r"^#{1,6} (.+)$", doc.read_text(encoding="utf-8"), re.MULTILINE)
            sections[doc] = {re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-") for title in titles}
        for counterparts, locale in ((pairs, english), ({v: k for k, v in pairs.items()}, guides - english)):
            for doc, other in counterparts.items():
                with self.subTest(doc=doc.relative_to(ROOT)):
                    intro = doc.read_text(encoding="utf-8").split("## ", 1)[0]
                    self.assertIn(f"]({other.name})", intro)
                    reached = set()
                    for target, fragment in links(doc):
                        if target not in guides or target == other:
                            continue
                        self.assertIn(target, locale)
                        if fragment:
                            self.assertIn(fragment, sections[target], target.name)
                        reached.add(target)
                    if doc.parent == ROOT and doc.name.startswith("README."):
                        self.assertEqual(reached - {doc}, locale - {doc})

    def test_readmes_link_to_each_other_and_pair_each_feature_with_a_localized_capture(self):
        def captures(doc, translation, directory):
            text = (ROOT / doc).read_text(encoding="utf-8")
            self.assertIn(f"]({translation})", text.split("## ", 1)[0])
            names = []
            for part in re.split(r"^### ", text, flags=re.MULTILINE)[1:]:
                with self.subTest(doc=doc, feature=part.splitlines()[0]):
                    images = re.findall(r"!\[([^\]]+)\]\(([^)]+)\)", part)
                    self.assertEqual(len(images), 1)
                    alt, href = images[0]
                    image = Path(href)
                    self.assertTrue(alt.strip())
                    self.assertEqual(image.parent, directory)
                    self.assertTrue((ROOT / image).read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
                    names.append(image.name)
            self.assertGreaterEqual(len(set(names)), 12)
            self.assertEqual(len(names), len(set(names)))
            return names

        folder = Path("screenshots")
        english = captures("README.md", "README.zh-CN.md", folder)
        chinese = captures("README.zh-CN.md", "README.md", folder / "zh-CN")
        self.assertEqual(english, chinese)
        for name in english:
            self.assertNotEqual((ROOT / folder / name).read_bytes(),
                                (ROOT / folder / "zh-CN" / name).read_bytes(), name)

    def test_wheel_quickstarts_define_all_maintenance_paths(self):
        # A wheel user skips the source installation block entirely.
        for name in ("PORTABLE.md", "PORTABLE.zh-CN.md"):
            with self.subTest(doc=name):
                blocks = re.findall(r"^```sh\n(.*?)^```$", (ROOT / name).read_text(encoding="utf-8"),
                                    re.MULTILINE | re.DOTALL)
                wheel, = (block for block in blocks if "pip install" in block and ".whl" in block)
                paths = re.findall(r'^(SE_\w+)="([^"]+)"$', wheel, re.MULTILINE)
                values = {"HOME": "/tmp/example home"}
                for key, template in paths:
                    values[key] = re.sub(r"\$(\w+)", lambda m: values[m[1]], template)
                self.assertEqual(values.get("SE_APP"), values["SE_HOME"] + "/skill-engine.pyz")
                self.assertEqual(values.get("SE_WORK"), values["SE_HOME"] + "/workspace")

    def test_demo_works_offline_from_an_unrelated_directory(self):
        with TemporaryDirectory() as temp:
            home = Path(temp).resolve()
            app = home / "demo app"
            env = dict(HOME=temp, CODEX_HOME=str(home / ".codex"), PATH=os.environ["PATH"],
                       PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1")
            def run(*cmd):
                raw = subprocess.check_output(cmd, cwd=home, env=env, timeout=30)
                return json.loads(raw)

            run(ROOT / "setup.sh", "--standalone", "--home", app,
                "--library", ROOT / "examples/demo/skills")
            entry = app / "skill-engine.pyz"
            status = run(sys.executable, entry, "doctor")
            self.assertEqual(status["backend"], "directory")
            self.assertEqual(status["invalid_entries"], 0)
            route = run(sys.executable, entry, "route", "release-notes", "--read")
            self.assertEqual((route["decision"], route["selected"]), ("select", "release-notes"))
            self.assertIn("upgrade-guide", route["document"]["content"])
            analysis = run(sys.executable, entry, "governance")
            self.assertFalse(analysis["inputs"]["online"])
            self.assertEqual(analysis["summary"]["pairs"], 6)
            skills = {row["name"]: row for row in analysis["skills"]}
            self.assertEqual(len(skills), 4)
            self.assertIn("release-notes", skills["upgrade-guide"]["required_by"])
            self.assertEqual(skills["upgrade-guide"]["advice"]["action"], "keep")
            self.assertFalse((home / ".skills-manager").exists())
