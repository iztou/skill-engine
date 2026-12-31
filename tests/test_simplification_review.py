"""The standalone acceptance report checks the snapshot, not operator labels."""
from copy import deepcopy
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from skill_engine.governance.analysis import analyze
from tools.review_simplification import audit, render


class Acceptance(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = root = Path(temp.name).resolve()
        base = root / "skills" / "asset"
        base.mkdir(parents=True)
        self.guide = base / "SKILL.md"
        self.guide.write_text("---\nname: asset\n---\n# Notes\n- Limit: 7 days\n")
        db = sqlite3.connect(root / "skills-manager.db")
        try:
            db.execute("CREATE TABLE skills (id,name,description,central_path,enabled,status,source_type)")
            db.execute("INSERT INTO skills VALUES ('private-id','asset','Display only',?,1,'ok','local')",
                       (str(base),))
            db.commit()
        finally:
            db.close()
        self.scan = analyze(root,snapshot=True)
        self.earlier = deepcopy(self.scan)
        self.earlier["skills"][0]["advice"].pop("assessment")
        self.row = self.scan["skills"][0]
        self.item = self.row["advice"]["assessment"]

    def test_private_details_not_copied_and_optional_baseline(self):
        report = audit(self.scan, self.root)
        self.assertEqual(report["answered"],1)
        self.assertIsNone(report["changed"])
        self.assertGreater(report["checked_lines"],0)
        self.assertNotIn("private-id",str(report))
        self.assertNotIn(str(self.root),str(report))
        self.assertEqual(audit(self.scan,self.root,self.earlier)["changed"],0)
        self.earlier["skills"][0]["advice"]["action"]="review"
        self.assertEqual(audit(self.scan,self.root,self.earlier)["changed"],1)
        self.earlier["skills"][0]["upstream"]["revision"]="different"
        with self.assertRaises(ValueError):
            audit(self.scan,self.root,self.earlier)

    def test_empty_answers_rejected(self):
        self.item["why"]=" "
        with self.assertRaises(ValueError):
            audit(self.scan,self.root)

    def test_no_invented_quote_or_wrong_line_is_accepted(self):
        sample = next(e for e in self.item["losses"] if e["line"])
        sample["line"]=2
        with self.assertRaises(ValueError):
            audit(self.scan,self.root)
        sample.update(line=5,text="正文要点「Not a fact」")
        with self.assertRaises(ValueError):
            audit(self.scan,self.root)

    def test_unlisted_attachment_and_changed_snapshot_rejected(self):
        self.item["losses"][0].update(path="../secret")
        with self.assertRaises(ValueError):
            audit(self.scan,self.root)
        self.guide.write_text("changed")
        with self.assertRaises(ValueError):
            audit(self.earlier,self.root)

    def test_cannot_assign_missing_or_self_as_successor(self):
        for uid in ["private-id","unknown"]:
            with self.subTest(uid=uid),self.assertRaises(ValueError):
                self.item["successor"].update(status="partial",targets=[dict(id=uid,name="asset",reference="")])
                audit(self.scan,self.root)

    def test_html_escapes_untrusted_data(self):
        html = render(dict(name="</script><script>alert(1)</script>"),template="DATA __REVIEW_DATA__")
        self.assertNotIn("<script>",html)
        self.assertIn(r"\u003c",html)
