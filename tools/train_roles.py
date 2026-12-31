"""Fit an optional, tiny linear classifier on the packaged actions and *retired* synthetic tasks.

Run in a clean source checkout with the optional local semantic dependencies.
No access to Agent state, local guides, events or network. The allowlist is
deliberately closed. Held-out, live and multi-task prompts are not inputs.
"""

import argparse
from base64 import b64encode
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from skill_engine import rulebook
from skill_engine.retrieval import norm
from skill_engine.semantic import REVISION, SemanticIndex
from skill_engine.task_model import NATIVE, Model, terms


RETIRED = (2, 3, 4, 5, 6, 7, 8, 9)
WORD_WEIGHT = 1.2
L2 = .65


def records():
    for name, prompts in rulebook.actions().items():
        for prompt in prompts:
            yield 0, name, norm(prompt)
    for number in RETIRED:
        source = ROOT / "tests" / "quality" / f"acceptance-v{number}.json"
        raw = source.read_bytes()
        if sha256(raw).hexdigest() != source.with_suffix(".sha256").read_text().strip():
            raise ValueError("unexpected development batch")
        for row in json.loads(raw):
            if row["group"] == "multi" or row.get("skill") == "skill-discovery":
                continue
            name = NATIVE if row["group"] == "none" else row["skill"]
            yield number, name, norm(row["query"])


def fit(np, rows, vectors):
    # Dual ridge regression. Labels are families, never implementations,
    # policy outcomes or source IDs. Limit the influence of frequent classes.
    labels = sorted({name for _, name, _ in rows})
    values = np.array([[label == name for label in labels] for _, name, _ in rows], dtype=np.float64)
    weights = values @ np.minimum(1., 8. / values.sum(axis=0))
    center = weights @ vectors / weights.sum()
    tokens = [terms(text) for _, _, text in rows]
    counts = Counter(token for tokens_i in tokens for token in tokens_i)
    words = sorted(token for token, n in counts.items() if n >= 4)
    idf = [round(math.log1p(len(rows) / counts[w]), 6) for w in words]
    word_features = np.array([[w in row for w in words] for row in tokens], dtype=np.float64) * idf
    word_features /= np.maximum(.001, np.linalg.norm(word_features, axis=1, keepdims=True))
    features = np.concatenate((vectors - center, word_features * math.sqrt(WORD_WEIGHT)), axis=1)
    coeff = features.T @ np.linalg.solve(features @ features.T + np.diag(L2 / weights), values)
    coeff[vectors.shape[1]:] *= math.sqrt(WORD_WEIGHT)
    bias = -center @ coeff[:vectors.shape[1]]
    matrix = np.vstack([bias, coeff])
    scale = round(float(abs(matrix).max()) / 127, 9)
    data = b64encode(np.rint(matrix / scale).clip(-127, 127).astype(np.int8).tobytes()).decode("ascii")
    return dict(schema=1, encoder=REVISION, labels=labels, features=words, idf=idf, scale=scale, coefficients=data)


def encode(index, rows):
    # Encode separately, as at inference. No quantization statistics cross a fold boundary.
    return index.np.stack([index._encode([text])[0] for _, _, text in rows])


def cross_validate(index, rows, vectors):
    result = {}
    np = index.np
    for held in RETIRED:
        train = np.array([n != held for n, _, _ in rows])
        data = fit(np, [r for r in rows if r[0] != held], vectors[train])
        model = Model(data, np)
        stats = Counter()
        for (_, expected, text), embedding in zip([r for r in rows if r[0] == held], vectors[~train]):
            vote = model.vote(embedding, text)
            correct = expected == vote.name
            stats["total"] += 1
            stats["top"] += correct
            if expected == NATIVE:
                stats["native"] += 1
                stats["native_correct"] += correct
            if vote.score >= .23 and vote.gap >= .09 and vote.name != NATIVE:
                stats["confident"] += 1
                stats["confident_correct"] += correct
                stats["confident_on_native"] += expected == NATIVE
        result[f"v{held}"] = dict(stats)
    return result


def write(path, data):
    with path.open("x", encoding="utf-8") as out:
        json.dump(data, out, separators=(",", ":"), ensure_ascii=False)
        out.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=ROOT / ".models/mini")
    parser.add_argument("--out", type=Path, required=True, help="new JSON file, cannot overwrite")
    parser.add_argument("--folds", type=Path, help="new diagnostics JSON for leave-one-batch-out evaluation")
    args = parser.parse_args()
    index = SemanticIndex(args.model)
    rows = list(records())
    vectors = encode(index, rows)
    data = fit(index.np, rows, vectors)
    Model(data, index.np)
    if args.folds:
        write(args.folds, cross_validate(index, rows, vectors))
    write(args.out, data)
    print(len(rows), "training examples,", len(data["labels"]), "labels,", len(data["features"]), "terms")


if __name__ == "__main__":
    main()
