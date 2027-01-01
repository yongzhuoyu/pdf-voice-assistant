"""Turns a question into the few passages Claude answers from.

Two searches, then a reranker (ADR 0004), whose order is combined with the
meaning search's (ADR 0014).
"""

from __future__ import annotations

import threading

from sentence_transformers import CrossEncoder

from app import config
from app.chunker import ChunkedBook, ParentChunk
from app.indexer import HybridIndex


def _rrf_fuse(*rankings: list[str], k: int = config.RRF_K) -> list[str]:
    """Merge ranked lists of ids, best first, using positions instead of scores."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, cid in enumerate(ranking, start=1):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
    return sorted(scores, key=scores.get, reverse=True)


_reranker: CrossEncoder | None = None
_reranker_lock = threading.Lock()


def get_reranker() -> CrossEncoder:
    """The reranker, loaded on first use and shared by every book."""
    global _reranker
    with _reranker_lock:
        if _reranker is None:
            _reranker = CrossEncoder(config.RERANK_MODEL)
        return _reranker


class Retriever:
    """Search over one indexed book."""

    def __init__(self, index: HybridIndex, chunked: ChunkedBook):
        self.index = index
        self.parents: dict[str, ParentChunk] = {p.id: p for p in chunked.parents}
        self._reranker = get_reranker()

    def retrieve(self, query: str, *, top_k: int = config.FINAL_TOP_K) -> list[ParentChunk]:
        """The parent chunks most likely to answer the question, best first."""
        dense = [cid for cid, _ in self.index.dense_search(query, config.DENSE_TOP_K)]
        bm25 = [cid for cid, _ in self.index.bm25_search(query, config.BM25_TOP_K)]
        candidates = _rrf_fuse(dense, bm25)[:config.RERANK_TOP_K]
        if not candidates:
            return []

        # The reranker alone sometimes drops a passage the meaning search put first.
        order = _rrf_fuse(dense, self._rerank(query, candidates))

        # Small passages are searched; the larger one around each is what Claude reads.
        parent_ids = dict.fromkeys(self.index.by_id[cid].parent_id for cid in order)
        return [self.parents[pid] for pid in list(parent_ids)[:top_k]]

    def _rerank(self, query: str, ids: list[str]) -> list[str]:
        scores = self._reranker.predict([(query, self.index.by_id[cid].text) for cid in ids])
        ranked = sorted(zip(ids, scores), key=lambda pair: pair[1], reverse=True)
        return [cid for cid, _ in ranked]
