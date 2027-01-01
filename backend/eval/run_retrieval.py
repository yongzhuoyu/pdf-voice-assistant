"""Does search find the passage that holds the answer, and which stage helps?

    python -m eval.run_retrieval                  # qa_set.json
    python -m eval.run_retrieval fresh_set.json   # the questions behind ADR 0014

Each question lists the child passages that answer it. A question
counts as found if one of their parents is among the five the app would send to
Claude (recall@5). MRR also rewards ranking it higher: 1 for first, 1/2 for
second, and so on, 0 if it is missing.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Callable

import numpy as np
from rank_bm25 import BM25Okapi

from app import config
from app.chunker import ChildChunk
from app.contextualizer import embedding_text
from app.embedder import LocalEmbedder
from app.indexer import _tokenize
from app.retriever import Retriever, _rrf_fuse
from eval.shared import CACHE_DIR, EVAL_DIR, load_questions, load_retrievers

TODAY = "rerank, fused with dense (today)"
MISSING = float("inf")
Ranking = list[str]  # child ids, best first


def child_text(child: ChildChunk) -> str:
    return child.text


def rerank(retriever: Retriever, question: str, ids: Ranking,
           text_of: Callable[[ChildChunk], str]) -> Ranking:
    """The app's rerank step, with a choice of what the reranker reads."""
    ids = ids[:config.RERANK_TOP_K]
    scores = retriever._reranker.predict(
        [(question, text_of(retriever.index.by_id[i])) for i in ids])
    return [ids[i] for i in np.argsort(-scores, kind="stable")]


def ids_of(found: list[tuple[str, float]]) -> Ranking:
    return [child_id for child_id, _ in found]


def top_parents(retriever: Retriever, ids: Ranking) -> list[str]:
    parents = dict.fromkeys(retriever.index.by_id[i].parent_id for i in ids)
    return list(parents)[:config.FINAL_TOP_K]


def rank_all_ways(retriever: Retriever, question: str, local: LocalSearch) -> dict[str, Ranking]:
    """Today's search, its parts on their own, and the changes worth trying."""
    dense = ids_of(retriever.index.dense_search(question, config.DENSE_TOP_K))
    bm25 = ids_of(retriever.index.bm25_search(question, config.BM25_TOP_K))
    fused = _rrf_fuse(dense, bm25)
    reranked = rerank(retriever, question, fused, child_text)
    with_context = rerank(retriever, question, fused, embedding_text)
    rankings = {
        "dense only": dense,
        "BM25 only": bm25,
        "dense + BM25 fused": fused,
        "fused + rerank": reranked,
        "fused + rerank with context": with_context,
        TODAY: _rrf_fuse(dense, reranked),
    }
    for label, text_of in (("with", embedding_text), ("without", child_text)):
        dense, bm25 = map(ids_of, local.search(question, text_of))
        fused = _rrf_fuse(dense, bm25)
        rankings |= {
            f"local dense, {label} context": dense,
            f"BM25, {label} context": bm25,
            f"local fused, {label} context": fused,
            f"local fused + rerank, {label} context": rerank(
                retriever, question, fused, child_text),
        }
    return rankings


class LocalSearch:
    """Both searches over one book in memory, with the free local embedder, to
    compare passages indexed with and without their context sentence."""

    def __init__(self, name: str, children: list[ChildChunk]):
        self._ids = [c.id for c in children]
        self._embedder = LocalEmbedder()
        self._indexes = {}
        for text_of in (embedding_text, child_text):
            texts = [text_of(c) for c in children]
            path = CACHE_DIR / f"local_{name}_{text_of.__name__}.npy"
            if not path.exists():
                CACHE_DIR.mkdir(exist_ok=True)
                np.save(path, np.array(self._embedder.embed_passages(texts)))
            self._indexes[text_of] = np.load(path), BM25Okapi([_tokenize(t) for t in texts])

    def search(self, question: str, text_of) -> tuple[list, list]:
        vectors, bm25 = self._indexes[text_of]
        # The local model's vectors have length 1, so this is cosine similarity.
        dense = vectors @ np.array(self._embedder.embed_question(question))
        return (self._top(dense, config.DENSE_TOP_K),
                self._top(bm25.get_scores(_tokenize(question)), config.BM25_TOP_K))

    def _top(self, scores: np.ndarray, k: int) -> list[tuple[str, float]]:
        order = np.argsort(-scores, kind="stable")[:k]
        return [(self._ids[i], scores[i]) for i in order if scores[i] > 0]


def run(question_file: str) -> None:
    books, questions = load_questions(question_file)
    questions = [q for q in questions if q["passages"]]
    retrievers = load_retrievers(books)
    local = {name: LocalSearch(name, r.index.children) for name, r in retrievers.items()}

    rows = []
    for q in questions:
        retriever = retrievers[q["book"]]
        wanted = {retriever.index.by_id[i].parent_id for i in q["passages"]}
        rankings = rank_all_ways(retriever, q["question"], local[q["book"]])
        parents = {name: top_parents(retriever, ids) for name, ids in rankings.items()}
        # Fail loudly if the app's search changes and this copy of it does not.
        assert parents[TODAY] == [p.parent_id for p in retriever.retrieve(q["question"])]
        ranks = {name: next((n for n, p in enumerate(found, 1) if p in wanted), None)
                 for name, found in parents.items()}
        rows.append({**q, "ranks": ranks, "parents": parents, "rankings": rankings})

    results = EVAL_DIR / f"results_retrieval_{Path(question_file).stem}.json"
    results.write_text(json.dumps(rows, indent=1))
    print_table(rows)
    print_failures(rows, retrievers)


def print_table(rows: list[dict]) -> None:
    books = [r["book"] for r in rows]
    print(f"\n{len(rows)} questions: {books.count('python')} python, {books.count('git')} git.")
    print("Found in the first 1, 3 and 5 passages; then the top five for each book.")
    print("higher/lower: questions whose right passage ranks above/below today's search.")
    print("+ and - name the questions found or lost in the top five against today.\n")
    print(f"{'':40}{'@1':>4}{'@3':>4}{'@5':>4}{'MRR':>6}{'python':>8}{'git':>5}{'higher':>8}{'lower':>7}")
    for name in rows[0]["ranks"]:
        ranks = [r["ranks"][name] or MISSING for r in rows]
        today = [r["ranks"][TODAY] or MISSING for r in rows]
        at = [sum(rank <= k for rank in ranks) for k in (1, 3, 5)]
        by_book = [sum(rank <= 5 for rank, b in zip(ranks, books) if b == book)
                   for book in ("python", "git")]
        changed = [("+" if rank <= 5 else "-") + r["id"] for r, rank, was in zip(rows, ranks, today)
                   if (rank <= 5) != (was <= 5)]
        print(f"{name:40}{at[0]:>4}{at[1]:>4}{at[2]:>4}{sum(1 / rank for rank in ranks) / len(rows):>6.2f}"
              f"{by_book[0]:>8}{by_book[1]:>5}"
              f"{sum(rank < was for rank, was in zip(ranks, today)):>8}"
              f"{sum(rank > was for rank, was in zip(ranks, today)):>7}   {' '.join(changed)}")


def print_failures(rows: list[dict], retrievers: dict[str, Retriever]) -> None:
    """For each question today's search misses, the last stage that still had it."""
    missed = [r for r in rows if not r["ranks"][TODAY]]
    print(f"\nMissed today: {len(missed)}. Best position of a right passage at each stage:")
    for r in missed:
        print(f"  {r['id']} {r['question']}")
        for name in ("dense only", "BM25 only", "dense + BM25 fused", "fused + rerank", TODAY):
            by_id = retrievers[r["book"]].index.by_id
            wanted = {by_id[i].parent_id for i in r["passages"]}
            place = next((n for n, i in enumerate(r["rankings"][name], 1)
                          if by_id[i].parent_id in wanted), None)
            print(f"      {name:26}{place or 'not found'}")


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "qa_set.json")
