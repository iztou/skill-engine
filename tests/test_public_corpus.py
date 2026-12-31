"""Public prompts and the historical first-run claims are separate editions."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import quality_eval as gate
from skill_engine.service import Service
from skill_engine.workspace import Workspace

DATA = Path(__file__).resolve().parent / "quality"
INTERVIEW = "demo-mock-interview"


class PublicCorpus(TestCase):
    def test_public_scenarios_keep_their_groups_and_permissions(self):
        groups = Counter()
        keys = {}
        for stem in ["blind-v1", *(f"acceptance-v{i}" for i in range(1, 16))]:
            rows = json.loads((DATA / f"{stem}.json").read_bytes())
            if stem not in ("blind-v1", "acceptance-v1"):
                gate.v2().validate(rows)
            for row in rows:
                skills = [item["skill"] for item in row.get("targets", [])] + [row.get("skill")]
                if INTERVIEW not in skills:
                    continue
                groups[row["group"]] += 1
                keys.setdefault(stem, []).append(row["id"])
                self.assertNotIn(INTERVIEW, row["query"])
                if row["group"] == "disabled":
                    self.assertEqual((row["disabled"], row["expect"]), (INTERVIEW, "blocked"))
        self.assertEqual(groups, dict(single=13, disabled=5, multi=4, task=3))
        index = json.loads((DATA / "public-edition.json").read_bytes())
        self.assertEqual(keys, {stem: entry["cases"] for stem, entry in index["suites"].items()})

    def test_public_pins_cannot_replace_first_run_claims(self):
        index = json.loads((DATA / "public-edition.json").read_bytes())
        for stem, item in index["suites"].items():
            with self.subTest(suite=stem):
                path = DATA / f"{stem}.json"
                raw = path.read_bytes()
                digest = sha256(raw).hexdigest()
                self.assertEqual(item["public"], dict(file_sha256=digest, corpus_sha256=gate.fingerprint(json.loads(raw))))
                self.assertNotEqual(item["public"]["file_sha256"], item["original"]["file_sha256"])
                self.assertNotEqual(item["public"]["corpus_sha256"], item["original"]["corpus_sha256"])
                if stem in ("blind-v1", "acceptance-v1"):
                    self.assertEqual(json.loads(raw), gate.cases(stem.split("-")[0]))
                else:
                    self.assertEqual(path.with_suffix(".sha256").read_text().strip(), digest)
                    if stem != "acceptance-v2":
                        self.assertEqual(json.loads(path.with_suffix(".first.json").read_bytes()), item["original"])

    def test_public_replay_and_hybrid_answer_use_the_example_skill(self):
        replay = json.loads((DATA / "paired-v1.json").read_bytes())
        for section, key in (("blind", "B050-zh"), ("blind", "B050-en"), ("acceptance", "A048-zh")):
            self.assertIn(INTERVIEW, {entry.get("selected") for entry in replay[section][key].values()})
        cases = json.loads((DATA.parent / "hybrid_cases.json").read_bytes())
        case, = [row for row in cases if INTERVIEW in row[1].split()]
        self.assertEqual(case[2].split("|")[0], "references/practice.md")

    def test_interview_example_can_answer_the_hybrid_question_and_respects_blocks(self):
        # Only the fixture directory is visible to this temporary installation.
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            library = DATA.parent / "fixtures/skills"
            config = dict(schema=1, type="directory", library=str(library), workspace="workspace")
            (root / "skill-engine.json").write_text(json.dumps(config), encoding="utf-8")
            workspace = Workspace(root / "workspace")
            workspace.register("generic")
            service = Service(root, workspace=workspace)
            examples = json.loads((DATA / "blind-v1.json").read_bytes())
            for row in examples:
                if row.get("skill") == INTERVIEW:
                    reply = service.call("route", {"query": row["query"], "read": True}, record=False)
                    self.assertEqual(reply.get("selected"), INTERVIEW)
                    self.assertIn("references/practice.md", reply["document"]["content"])
            file = service.call("load", {"name": INTERVIEW, "file": "references/practice.md"}, record=False)
            self.assertIn("Mock interview", file["document"]["content"])
            workspace.change("generic", 0, changes={INTERVIEW: "disabled"})
            for version in (4, 10, 12, 13, 15):
                rows = json.loads((DATA / f"acceptance-v{version}.json").read_bytes())
                row, = [r for r in rows if r.get("disabled") == INTERVIEW]
                result = service.call("route", {"query": row["query"], "read": True}, record=False)
                self.assertNotIn("document", result)
                self.assertEqual(result["decision"], "blocked", row["id"])
