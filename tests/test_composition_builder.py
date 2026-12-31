"""Only a self-contained, byte-preserving, read-only pair qualifies for the pilot."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from skill_engine import composition_builder as builder
from skill_engine.governance.inventory import package
from skill_engine.portable_home import local_entry


class CompositionBuilderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.audit, self.review = builder.MEMBERS
        self.sources = {name: self.home / name for name in builder.MEMBERS}
        for base in self.sources.values():
            base.mkdir()
        self.audit_doc = self.sources[self.audit] / "SKILL.md"
        self.review_doc = self.sources[self.review] / "SKILL.md"
        self.audit_body = b"\r\nAudit the repository.\r\n---\r\nTrace flows.  \r\n"
        self.review_body = "\n## 变更审查\nRead callers and tests.".encode()
        self.audit_doc.write_bytes(
            b"---\r\nname: ponytail-audit\r\ndescription: >\r\n  Audit a repo.\r\n---\r\n"
            + self.audit_body)
        self.review_doc.write_bytes(
            b"---\nname: 'ponytail-review'\ndescription: Review the patch\n---\n" + self.review_body)

    def materialize(self, files):
        root = self.home / builder.NAME
        for name, raw in files.items():
            path = root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(raw)
        return root

    def test_standalone_bundle_is_lossless_and_deterministic(self):
        files = builder.build(self.sources)
        self.assertEqual(files, builder.build(dict(reversed(self.sources.items()))))
        self.assertEqual(set(files), {"SKILL.md", "references/audit.md", "references/review.md"})
        self.assertEqual(files["references/audit.md"], self.audit_body)
        self.assertEqual(files["references/review.md"], self.review_body)
        guide = files["SKILL.md"].decode()
        for text in ("references/audit.md", "references/review.md", "repository", "changes",
                     "全仓", "变更", "只读", "澄清", "last commit"):
            self.assertIn(text, guide)
        self.assertNotIn(str(self.home), guide)
        self.assertNotIn("Audit the repository.\r\n---", guide)
        root = self.materialize(files)
        self.assertEqual(builder.read_package(root), files)
        self.assertEqual(builder.digest(files), package(root)["hash"])
        skill, enabled, _ = local_entry(root)
        self.assertTrue(enabled)
        self.assertEqual(skill.name, "ponytail-quality")
        self.assertIn("全仓", skill.description)
        self.assertFalse(builder.diff(files, files))

    def test_body_change_invalidates_cached_entry_without_editing_other_mode(self):
        old = builder.build(self.sources)
        self.review_doc.write_bytes(self.review_doc.read_bytes() + b"\nCheck regressions.\n")
        new = builder.build(self.sources)
        self.assertEqual(old["references/audit.md"], new["references/audit.md"])
        self.assertNotEqual(old["SKILL.md"], new["SKILL.md"])
        self.assertRegex(new["SKILL.md"].decode().strip(), r"<!-- .*?[0-9a-f]{64} -->$")
        self.assertNotEqual(builder.digest(old), builder.digest(new))
        delta = builder.diff(old, new)
        self.assertIn("references/review.md", delta)
        self.assertIn("+Check regressions.", delta)
        self.assertLess(delta.index("+Check regressions."), delta.index("references-sha256"))
        self.assertNotIn("+++ b/references/audit.md", delta)
        self.assertIn("--- /dev/null", builder.diff({}, new))

    def test_description_only_change_preserves_output(self):
        old = builder.build(self.sources)
        self.audit_doc.write_bytes(self.audit_doc.read_bytes().replace(b"Audit a repo.", b"A revised summary."))
        self.assertEqual(old, builder.build(self.sources))

    def test_reject_incomplete_or_incompatible_inputs(self):
        for sources in ({self.audit: self.sources[self.audit]}, dict(self.sources, other=self.home),
                        {self.audit: self.sources[self.review], self.review: self.sources[self.audit]}):
            with self.subTest(case=list(sources)), self.assertRaises(ValueError):
                builder.build(sources)
        head = b"---\nname: ponytail-audit\n"
        for doc in (b"no metadata", head, b"---\n---\ntext", head + b"---\n  ",
                    head + b"name: ponytail-audit\n---\ntext",
                    head + b"disable-model-invocation: true\n---\ntext",
                    head + b"allowed-tools: Bash\n---\ntext",
                    head + b"---\n\xff", head + b"---\nhello\0there",
                    head + b"---\n" + b"a" * (97 * 1024)):
            with self.subTest(start=doc[:60]), self.assertRaises(ValueError):
                self.audit_doc.write_bytes(doc)
                builder.build(self.sources)

    def test_reject_new_dependencies(self):
        original = self.audit_doc.read_bytes()
        for reference in ("Run scripts/check.py", "Read [guide](guide.md)", "Load ../other/SKILL.md",
                          "请先读取 references/tips.md", "Use $SKILL_DIR/bin/check", "Run mcp__other__check",
                          "Required skill: another-helper", "Read /Users/somebody/.tools/guide.md",
                          "Run python3 check.py", "Use the other-skill skill."):
            with self.subTest(reference=reference), self.assertRaises(ValueError):
                self.audit_doc.write_bytes(original + reference.encode())
                builder.build(self.sources)

    def test_sources_require_exact_paths_and_plain_files(self):
        extra = self.audit_doc.parent / "scripts"
        extra.mkdir()
        with self.assertRaises(ValueError):
            builder.build(self.sources)
        extra.rmdir()
        self.audit_doc.chmod(0o755)
        with self.assertRaises(ValueError):
            builder.build(self.sources)
        self.audit_doc.chmod(0o644)
        alias = self.home / "alias"
        alias.symlink_to(self.audit_doc.parent)
        with self.assertRaises(ValueError):
            builder.build({**self.sources, self.audit: alias})
        library = self.home / "aliased-library"
        library.symlink_to(self.home)
        with self.assertRaises(ValueError):
            builder.build({**self.sources, self.audit: library / self.audit})
        target = self.audit_doc.rename(self.home / "other.md")
        self.audit_doc.symlink_to(target)
        with self.assertRaises(ValueError):
            builder.build(self.sources)
        self.audit_doc.unlink()
        os.mkfifo(self.audit_doc)
        with self.assertRaises(ValueError):
            builder.build(self.sources)

    def test_read_package_rejects_invalid_tree_and_link_traversal(self):
        root = self.materialize(builder.build(self.sources))
        references = root / "references"
        for folder in (root, references):
            extra = folder / "extra"
            extra.write_text("untracked")
            with self.assertRaises(ValueError):
                builder.read_package(root)
            extra.unlink()
        originals = references.rename(self.home / "outside")
        references.symlink_to(originals)
        with self.assertRaises(ValueError):
            builder.read_package(root)
        references.unlink()
        originals.rename(references)
        entry = references / "audit.md"
        entry.unlink()
        with self.assertRaises(ValueError):
            builder.read_package(root)
        entry.symlink_to(self.audit_doc)
        with self.assertRaises(ValueError):
            builder.read_package(root)

    def test_read_package_rejects_changed_identity_and_executable_guides(self):
        root = self.materialize(builder.build(self.sources))
        guide = root / "SKILL.md"
        guide.chmod(0o755)
        with self.assertRaises(ValueError):
            builder.read_package(root)
        guide.chmod(0o644)
        guide.write_bytes(self.review_doc.read_bytes())
        with self.assertRaises(ValueError):
            builder.read_package(root)

    def test_diffs_are_bounded_and_keep_line_endings_visible(self):
        old = {"one.md": b"same"}
        self.assertIn("No newline", builder.diff(old, {"one.md": b"same\n"}))
        delta = builder.diff(old, {"one.md": ("多" * 30_000).encode()})
        self.assertLessEqual(len(delta.encode()), 32 * 1024)
        self.assertNotIn("\ufffd", delta)
        self.assertIn("截断", delta)
