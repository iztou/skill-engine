"""Offline MiniLM inference. Page vectors stay in memory. Only metadata vectors use disk."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
from hashlib import sha256
from pathlib import Path
import re
import sqlite3
from threading import Lock

from .examples import EXAMPLES, ENGLISH_EXAMPLES

_REQUEST = ContextVar("skill_engine_query_vectors", default=None)


@contextmanager
def vector_scope():
    """Share only embeddings, within one synchronous request including nested routing."""
    if _REQUEST.get() is not None:
        yield
        return
    memo = {}
    token = _REQUEST.set(memo)
    try:
        yield
    finally:
        memo.clear()
        _REQUEST.reset(token)

REVISION = "2c4055b12046f11709e9df2c122e59ffbdc2f900"
FILES = {
    "tokenizer.json": "b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441",
    "model_quantized.onnx": "66fc00f5f29afcaff34092e1bdd20008ca3918265a82fb9695a551e510cc4ebc",
}


def verify(path, expected):
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"model checksum mismatch: {path.name}")


class SemanticIndex:
    def __init__(self, model: Path, cache: Path | None = None):
        try:
            import numpy as np
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as e:
            raise RuntimeError("install skill-engine-local[semantic] first") from e
        for filename, digest in FILES.items():
            verify(model / filename, digest)
        self.np = np
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model / "model_quantized.onnx"), opts,
                                            providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(model / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=256)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        self.lock = Lock()
        self._prepare_lock = Lock()
        self._prepared = False
        self.cache = cache
        self.vectors = {}
        self.page_vectors = {}
        self.action_vectors = None
        self.encoded = 0
        self.hits = self.misses = 0
        self.page_hits = self.page_misses = 0
        if cache is not None:
            cache.mkdir(exist_ok=True, parents=True)
            with closing(self._connect()) as db:
                db.execute("CREATE TABLE IF NOT EXISTS vectors (digest TEXT PRIMARY KEY, vector BLOB NOT NULL)")

    def prepare(self, router_factory):
        """Warm the shared index before an opt-in desktop session can submit a task.

        Build no route or policy cache. Regular scoring still refreshes metadata
        as the catalog changes. A paused workspace can try again on next connect.
        """
        with self._prepare_lock:
            if self._prepared:
                return
            router = router_factory()
            if router is None:
                return
            with vector_scope():
                self.role_vote("warmup")
                self.action_scores("warmup")
                self.similarities([s for s in router.catalog.skills if s.name != "skill-discovery"], "warmup")
            self._prepared = True

    def _connect(self):
        return sqlite3.connect(self.cache / "mini-v1.sqlite", timeout=4)

    def _encode(self, texts):
        np = self.np
        tokens = self.tokenizer.encode_batch(texts)
        ids = np.asarray([t.ids for t in tokens], dtype=np.int64)
        mask = np.asarray([t.attention_mask for t in tokens], dtype=np.int64)
        hidden = self.session.run(["last_hidden_state"], {
            "input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids),
        })[0]
        # With L2 normalization, masked sums and masked means have the same direction.
        summed = (hidden * mask[:, :, None].astype(np.float32)).sum(axis=1)
        return summed / np.maximum(np.linalg.norm(summed, axis=1, keepdims=True), 1e-12)

    def _refresh(self, passages):
        fingerprints = [sha256((REVISION + ":single:256:" + text).encode()).hexdigest()
                        for text in passages]
        pending = {k: t for k, t in zip(fingerprints, passages) if k not in self.vectors}
        if self.cache is not None and pending:
            with closing(self._connect()) as db:
                for k in list(pending):
                    row = db.execute("SELECT vector FROM vectors WHERE digest=?", (k,)).fetchone()
                    if row and len(row[0]) == 384 * 4:
                        vector = self.np.frombuffer(row[0], dtype="<f4")
                        if abs(self.np.linalg.norm(vector) - 1) < 1e-4:
                            self.vectors[k] = vector
                            del pending[k]
        # Dynamic quantization can depend on other items in a batch. Keep the
        # same document vector after a full rebuild and a single-entry update.
        keys = list(pending)
        self.hits += len(fingerprints) - len(keys)
        self.misses += len(keys)
        for k in keys:
            self.vectors[k] = self._encode([pending[k]])[0]
            self.encoded += 1
        if self.cache is not None and keys:
            with closing(self._connect()) as db, db:
                db.executemany("INSERT OR REPLACE INTO vectors VALUES (?,?)",
                               ((k, self.vectors[k].astype("<f4").tobytes()) for k in keys))
        self.vectors = {k: self.vectors[k] for k in fingerprints}
        return self.np.stack([self.vectors[k] for k in fingerprints])

    def _query(self, query):
        memo = _REQUEST.get()
        key = self, query
        if memo is not None and key in memo:
            return memo[key]
        vector = self._encode([query])[0]
        if memo is not None and len(memo) < 24:
            memo[key] = vector
        return vector

    def role_vote(self, query):
        from .task_model import packaged
        with self.lock:
            return packaged().vote(self._query(query), query)

    def action_scores(self, query):
        """Average the two strongest examples per family, including unavailable families.

        Keep the quantization batches fixed across machines. Neither the
        short-lived query nor these packaged vectors enters the catalog cache.
        """
        from . import rulebook
        with self.lock:
            if self.action_vectors is None:
                examples = rulebook.actions()
                phrases = [text for group in examples.values() for text in group]
                vectors = self.np.concatenate([self._encode(phrases[i:i + 8])
                                               for i in range(0, len(phrases), 8)])
                self.action_vectors = (tuple(examples), vectors)
            names, vectors = self.action_vectors
            scores = (vectors @ self._query(query)).reshape(len(names), 4)
            scores.sort(axis=1)
            return dict(zip(names, scores[:, -2:].mean(axis=1).tolist()))

    def page_similarities(self, pages, query):
        """Short in-memory representations only. Never persist guide passages or user tasks."""
        samples = [p.title[:70] + ". " + " ".join(p.text.split())[:150] for p in pages]
        key = sha256("\0".join(samples).encode()).digest()
        with self.lock:
            vectors = self.page_vectors.get(key)
            if vectors is None:
                self.page_misses += 1
                vectors = self.np.concatenate([self._encode(samples[i:i+8])
                                               for i in range(0, len(samples), 8)])
                if len(self.page_vectors) >= 24:
                    self.page_vectors.pop(next(iter(self.page_vectors)))
                self.page_vectors[key] = vectors
            else:
                self.page_hits += 1
            return (vectors @ self._query(query)).tolist()

    def similarities(self, skills, query):
        if not skills:
            return {}
        passages = [s.name.replace("-", " ") + ". " + s.description
                    + " " + " ".join(s.tags) for s in skills]
        extras = [(i, table[s.name]) for table in (EXAMPLES, ENGLISH_EXAMPLES)
                  for i, s in enumerate(skills) if s.name in table]
        # Compare scheduling requests against a non-skill alternative, so
        # shared topic words alone do not trigger minute-taking.
        scheduling = ["安排会议时间并预约会议室", "Book a meeting room and schedule the next meeting."]
        with self.lock:
            vectors = self._refresh(passages + [example for _, example in extras] + scheduling)
            embedding = self._query(query)
            scores = vectors @ embedding
            # A final explicit question can be drowned out by lengthy background.
            # Retain most of the original score and give the question a second vote.
            sentences = re.split(r"[。！？]|(?<=[a-z0-9])[.!?]\s+", query.rstrip("?？"))
            last = sentences[-1].strip()
            if query.endswith(("?", "？")) and len(sentences) > 1 and len(last) >= 12:
                focus = self._encode([last])[0]
                scores = scores * 0.65 + (vectors @ focus) * 0.35
        for j, (i, _) in enumerate(extras):
            # E-commerce alone also describes product design and customer research.
            # Use the interview example only when the task concerns assessment.
            if (skills[i].name == "demo-mock-interview"
                    and not re.search(r"面试|考官|技术面|面经|考我|interview", query, re.I)):
                continue
            scores[i] = max(scores[i], scores[len(skills) + j])
        for i, skill in enumerate(skills):
            if skill.name in {"meeting-notes", "sprint-planner", "project-planner"}:
                if scores[-2:].max() > scores[i]:
                    scores[i] = min(scores[i], 0.29)
        return {s.id: round(float(v), 6) for s, v in zip(skills, scores)}
