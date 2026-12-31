"""An offline classifier used as evidence, never as a source of permissions or versions."""
from base64 import b64decode
from dataclasses import dataclass
from functools import lru_cache
import math
import re

from . import rulebook

NATIVE = "__native__"
WIDTH = 384
LABELS = 256
VOCABULARY = 4096
PATTERN = re.compile(r"[a-z0-9]{3,}|[\u3400-\u9fff]{2,}")


def terms(text):
    """Case-folded word features and overlapping Han bigrams. No query cache."""
    result = set()
    for word in PATTERN.findall(text):
        if word.isascii():
            result.add(word)
        else:
            result.update(word[i:i + 2] for i in range(len(word) - 1))
    return result


@dataclass(frozen=True)
class Vote:
    name: str
    score: float
    runner_up: str
    second: float

    @property
    def gap(self):
        return self.score - self.second

    def plausible(self, *, semantic_only=False):
        """A nearby family can prevent substitution. This never authorizes a delivery."""
        if self.name == NATIVE or self.score < .17:
            return ()
        # Without a recognized task, use the same uncertainty band as
        # the disagreement check. A disabled runner-up is still relevant.
        if self.gap <= (.06 if semantic_only else .035) and self.second >= .17 and self.runner_up != NATIVE:
            return self.name, self.runner_up
        return (self.name,)


def assess(index, query):
    if 8 <= len(query) <= 640 and getattr(index, "role_vote", None):
        return index.role_vote(query)
    return None


def unsupported(index, query, vote, top, skills):
    """Veto a semantic neighbor. Never change a decision to another family.

    Strong disagreement is sufficient. With a diffuse vote, keep the
    neighbor only if the action examples also support it. New local skills
    without examples retain the normal catalog threshold.
    """
    from .retrieval import norm
    if vote.name != top and vote.score >= .17:
        if vote.name == NATIVE and vote.gap >= .04:
            return True
        if vote.name != NATIVE and vote.gap >= .06 and any(norm(s.name) == vote.name for s in skills):
            return True
    if not getattr(index, "action_scores", None):
        return False
    scores = index.action_scores(query)
    if top not in scores:
        return False
    if vote.name == top:
        return scores[top] < .48 and scores[top] < max(scores.values()) - .05
    return scores[top] < max(.52, max(scores.values()) - .05)


class Model:
    def __init__(self, data, np):
        rulebook.validate(data, "encoder", "labels", "features", "idf", "scale", "coefficients")
        from .semantic import REVISION
        require = rulebook.require
        require(data["encoder"] == REVISION)
        labels, words = data["labels"], data["features"]
        rulebook.values(labels, LABELS)
        rulebook.values(words, VOCABULARY)
        require(NATIVE in labels and "skill-discovery" not in labels)
        require(all(rulebook.NAME.fullmatch(n) or n == NATIVE for n in labels))
        require(all(PATTERN.fullmatch(w) for w in words))
        require(isinstance(data["idf"], list) and len(data["idf"]) == len(words))
        scale = data["scale"]
        require(all(type(v) in (int, float) and 0 < v < 20 for v in [scale, *data["idf"]]))
        rows = 1 + WIDTH + len(words)
        raw = data["coefficients"]
        require(isinstance(raw, str) and len(raw) == (rows * len(labels) + 2) // 3 * 4)
        payload = b64decode(raw, validate=True)
        require(len(payload) == rows * len(labels))
        weights = np.frombuffer(payload, dtype=np.int8).reshape(rows, len(labels)).astype(np.float32) * scale
        self.labels = tuple(labels)
        self.words = dict(zip(words, data["idf"]))
        self.dense = weights[1:WIDTH + 1].T.copy()
        self.bias = weights[0]
        self.features = dict(zip(words, weights[WIDTH + 1:]))

    def vote(self, embedding, text):
        output = self.dense @ embedding + self.bias
        # Sort to make the exact accumulation order independent of PYTHONHASHSEED.
        active = sorted(terms(text) & self.words.keys())
        if active:
            length = math.sqrt(sum(self.words[w] ** 2 for w in active))
            for word in active:
                output += self.features[word] * (self.words[word] / length)
        a, b = output.argsort(kind="stable")[-2:]
        return Vote(self.labels[b], float(output[b]), self.labels[a], float(output[a]))


@lru_cache(maxsize=1)
def packaged():
    import numpy as np
    return Model(rulebook.load("roles"), np)
