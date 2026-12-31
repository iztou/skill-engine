"""The manual benchmark is an independent consumer of the public JSON."""
import unittest
from collections import Counter

from tools.compare_governance import assets, pair_scores, tally


class Scoring(unittest.TestCase):
    def test_equal_totals_are_not_agreement(self):
        rows = {name: dict(name=name, advice={"action":action}) for name,action in
                (("first","archive"),("second","keep"),("third","replace"))}
        scores = tally(rows,set(),{},{"second","third"})
        self.assertEqual(scores["retired"],scores["flagged"])
        self.assertEqual(scores["agreement"],1)
        self.assertEqual(scores["common"],1)
        self.assertEqual(scores["extra"],["first"])
        self.assertEqual(scores["missed"],["second"])

    def test_restore_requires_both_repository_and_folder(self):
        row = dict(name="name", advice={"action":"restore"}, upstream=dict(repo="Org/One",path="src/a", revision="b"))
        manual = {"id":dict(source_ref="org/one",source_ref_resolved="",source_subpath="src/b",source_revision="a")}
        self.assertEqual(tally({"id":row},{"id"},manual,set())["matched"],0)
        manual["id"]["source_subpath"]="src/a"
        result = tally({"id":row},{"id"},manual,set())
        self.assertEqual(result["matched"],1)
        self.assertEqual(result["revisions"],["name"])

    def test_reversed_pairs_not_promoted_to_merge_and_unreported_pairs_count_as_misses(self):
        report = dict(skills=[dict(id="1",name="first"),dict(id="2",name="last")], relations=[
            dict(left="1",right="2",kind="conflict",review_together=True,combination=False)])
        scores = pair_scores(report,[("last","first"),("last","other")])
        self.assertEqual((scores["related"],scores["together"],scores["combine"]),(1,1,0))

    def test_stage_id_check_rejects_a_shifted_deployment(self):
        item = dict(id="id", name="tool", source_type="git", deployments=[
            dict(agent="a",path="changed",mode="copy",recorded="ok")])
        stage = ({"id":item},Counter({("id","a","path","copy","ok"):1}))
        with self.assertRaises(ValueError):
            assets(dict(skills=[item]),stage)
