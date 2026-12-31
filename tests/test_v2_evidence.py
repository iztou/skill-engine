"""The evidence checker is offline. Never substitute a recheck for first results."""

from copy import deepcopy
import unittest

import verify_v2_evidence as audit


class Evidence(unittest.TestCase):
    def test_desktop_gate_requires_first_pass_and_all_controls(self):
        thresholds = dict(positive_min=16, choice_min=5, multi_min=5, clean_controls=6)
        first = dict(
            mode="first", passed=dict(single=6, choice=5, multi=5, none=3, blocked=3)
        )
        self.assertTrue(audit.desktop_gate(first, thresholds))
        self.assertFalse(audit.desktop_gate(dict(first, mode="recheck"), thresholds))
        for changes in [
            dict(multi=4, choice=6),
            dict(choice=4, multi=6),
            dict(single=5),
            dict(none=2),
        ]:
            trial = deepcopy(first)
            trial["passed"].update(changes)
            self.assertFalse(audit.desktop_gate(trial, thresholds))

    def test_segments_and_index_are_not_double_counted(self):
        row = dict(
            initial_bytes=6000,
            extra_bytes=12000,
            verified_bytes=13000,
            returned_bytes=3000,
            index_bytes=1000,
            summary_bytes=1000,
            pending_bytes=0,
            source_bytes=17000,
            saved_bytes=-1000,
        )
        audit.check_bytes(row)
        for changes in [
            dict(extra_bytes=12001),
            dict(initial_bytes=6001),
            dict(returned_bytes=0),
            dict(verified_bytes=16000),
            dict(saved_bytes=1000),
            dict(pending_bytes=-1, summary_bytes=1001),
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                audit.check_bytes(dict(row, **changes))

    def test_alternate_suggestion_for_blocked_intent_is_reported_even_without_body(
        self,
    ):
        example = dict(
            expected="blocked",
            active=False,
            load_allowed=False,
            replay=dict(delivered=True, summary=True, read_bytes=0),
        )
        self.assertTrue(audit.violation(example))
        self.assertFalse(audit.violation(dict(example, replay={})))
        self.assertTrue(audit.violation(dict(example, replay={}, load_allowed=True)))
        self.assertFalse(audit.violation(dict(example, expected="none")))
