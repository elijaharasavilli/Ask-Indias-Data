"""Retrieval over AID's knowledge base (definitions, units, caveats). This is the "R" in RAG.

The documents in knowledge/*.md are split into passages at each '# ' heading.
A question is matched to passages with BM25 (the classic search-engine ranking
formula), which needs no paid embedding API and is easy to explain and test.
The agent calls the search_docs tool and must cite the passage source it used.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "knowledge"
STOP = set("a an the of in on for to and or is are was were be by with as at from this that it its into per than then what "
           "which how why does do did can i me my you your have has get show tell about".split())


@dataclass(frozen=True)
class Passage:
    title: str
    source: str
    text: str


def tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words if w not in STOP]  # tiny stemmer


@lru_cache(maxsize=1)
def passages() -> tuple[Passage, ...]:
    out = []
    for f in sorted(DOCS.glob("*.md")):
        for block in re.split(r"^# ", f.read_text(encoding="utf-8"), flags=re.M):
            if not block.strip():
                continue
            title, _, body = block.partition("\n")
            m = re.search(r"^Source:\s*(.+)$", body, flags=re.M)
            source = m.group(1).strip() if m else f.name
            text = re.sub(r"^Source:.*\n?", "", body, flags=re.M).strip()
            out.append(Passage(title.strip(), source, text))
    return tuple(out)


class BM25:
    def __init__(self, docs: tuple[Passage, ...], k1: float = 1.5, b: float = 0.75):
        self.docs = docs
        # the title counts twice: a heading match is a strong signal
        self.toks = [tokens(d.title) * 2 + tokens(d.text) for d in docs]
        self.avg = sum(map(len, self.toks)) / max(1, len(self.toks))
        n = len(docs)
        df: dict[str, int] = {}
        for t in self.toks:
            for w in set(t):
                df[w] = df.get(w, 0) + 1
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}
        self.k1, self.b = k1, b

    def score(self, query: str, i: int) -> float:
        t = self.toks[i]
        s = 0.0
        for w in set(tokens(query)):
            f = t.count(w)
            if f:
                s += self.idf.get(w, 0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(t) / self.avg))
        return s

    def search(self, query: str, k: int = 3) -> list[tuple[float, Passage]]:
        scored = sorted(((self.score(query, i), d) for i, d in enumerate(self.docs)), key=lambda x: -x[0])
        return [(s, d) for s, d in scored[:k] if s > 0]


@lru_cache(maxsize=1)
def index() -> BM25:
    return BM25(passages())


def search_docs(query: str, k: int = 3) -> list[dict]:
    return [{"title": p.title, "source": p.source, "text": p.text, "score": round(s, 2)} for s, p in index().search(query, k)]


def format_hits(hits: list[dict]) -> str:
    if not hits:
        return "No matching passage in the knowledge base."
    return "\n\n".join(f"[{h['title']}] (source: {h['source']})\n{h['text']}" for h in hits)
