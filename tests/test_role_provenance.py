"""Check the bundled role vocabulary against its training inputs without loading MiniLM."""
from collections import Counter
from math import log1p
from unittest import TestCase

from skill_engine import rulebook
from skill_engine.retrieval import norm
from skill_engine.task_model import terms
from tools import train_roles


class RoleProvenance(TestCase):
    def test_packaged_vocabulary_matches_only_actions_and_retired_batches(self):
        retired = tuple(range(2, 10))
        self.assertEqual(train_roles.RETIRED, retired)
        rows = list(train_roles.records())
        self.assertEqual({batch for batch, _, _ in rows}, {0, *retired})
        actions = [(name, norm(text)) for name, texts in rulebook.actions().items() for text in texts]
        self.assertTrue([(name, text) for batch, name, text in rows if batch == 0] == actions,
                        "Training batch zero must contain exactly the packaged actions")

        counts = Counter(word for _, _, text in rows for word in terms(text))
        labels = sorted({name for _, name, _ in rows})
        features = sorted(word for word, count in counts.items() if count >= 4)
        idf = [round(log1p(len(rows) / counts[word]), 6) for word in features]
        model = rulebook.load("roles")
        # Avoid printing potentially private training content in a failing CI log.
        for key, expected in (("labels", labels), ("features", features), ("idf", idf)):
            with self.subTest(field=key):
                self.assertTrue(model[key] == expected, f"Stale {key}, rebuild roles with tools/train_roles.py")
