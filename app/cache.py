"""Answer cache: a question that was already answered comes back instantly.

The data never changes while the server runs, so a good answer stays correct.
Only first questions are cached (follow-ups depend on the conversation), only
successful answers are stored, and the cache is small and in memory (LRU).
On the free AI tier this matters a lot: popular questions cost no AI calls at all.
"""
from __future__ import annotations

import re
import threading
from collections import OrderedDict
from typing import Iterable, Iterator


def normalize(question: str) -> str:
    """'  Which STATE had the highest literacy in 2011? ' -> 'which state had the highest literacy in 2011'"""
    q = re.sub(r"\s+", " ", question.strip().lower())
    return q.rstrip("?.! ")


class AnswerCache:
    def __init__(self, max_items: int = 300):
        self.max_items = max_items
        self._data: OrderedDict[str, dict] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0

    def get(self, question: str) -> dict | None:
        k = normalize(question)
        with self._lock:
            ev = self._data.get(k)
            if ev is not None:
                self._data.move_to_end(k)
                self.hits += 1
            return ev

    def put(self, question: str, answer_event: dict) -> None:
        k = normalize(question)
        with self._lock:
            self._data[k] = answer_event
            self._data.move_to_end(k)
            while len(self._data) > self.max_items:
                self._data.popitem(last=False)

    def __len__(self) -> int:
        return len(self._data)

    def replay(self, answer_event: dict) -> Iterator[dict]:
        yield {"type": "step", "label": "Answered instantly: this question was asked before"}
        yield {**answer_event, "seconds": 0, "cached": True}

    def record(self, question: str, events: Iterable[dict]) -> Iterator[dict]:
        """Pass events through unchanged; remember the final answer if it was a clean success."""
        for ev in events:
            if ev.get("type") == "answer" and not (ev.get("table") or {}).get("error") and ev.get("answer"):
                self.put(question, ev)
            yield ev
