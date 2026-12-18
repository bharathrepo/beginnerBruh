"""Small in-memory vector index for the Ask feature (keyword fallback if no embeddings)."""
from __future__ import annotations

import re
import numpy as np
from .parser import Project


def _tokens(s):
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", s).replace("_", " ")
    return [t for t in re.findall(r"[a-zA-Z0-9]+", s.lower()) if len(t) > 2]


class Index:
    def __init__(self, project: Project, summaries: dict | None = None):
        self.ids, self.texts = [], []
        for c in project.chunks.values():
            s = (summaries or {}).get(c.id, c.doc)
            self.ids.append(c.id)
            self.texts.append(f"{c.file} :: {c.name} ({c.kind})\nSummary: {s}\n\n{c.code}"[:3000])
        self.vecs = None

    def build_vectors(self, llm, progress=None, batch=16):
        vecs = []
        for i in range(0, len(self.texts), batch):
            vecs += llm.embed(self.texts[i:i + batch])
            if progress:
                progress(min(1, (i + batch) / len(self.texts)), "Embedding chunks")
        m = np.array(vecs, dtype="float32")
        self.vecs = m / (np.linalg.norm(m, axis=1, keepdims=True) + 1e-9)

    def search(self, llm, query, k=5):
        if self.vecs is not None:
            try:
                q = np.array(llm.embed([query])[0], dtype="float32")
                q /= np.linalg.norm(q) + 1e-9
                scores = self.vecs @ q
                return [self.ids[i] for i in np.argsort(-scores)[:k]]
            except Exception:
                pass
        qt = set(_tokens(query))
        scores = []
        for cid, t in zip(self.ids, self.texts):
            head = set(_tokens(t.split("\n", 1)[0]))
            body = _tokens(t)
            scores.append(3 * len(qt & head) + sum(1 for w in body if w in qt) / (1 + len(body)) ** 0.3)
        return [self.ids[i] for i in np.argsort(scores)[::-1][:k]]
