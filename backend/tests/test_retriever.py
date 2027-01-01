"""How the two searches and the reranker combine, with stubs in their place."""

from types import SimpleNamespace

import pytest

from app import retriever
from app.chunker import ChildChunk, ChunkedBook, ParentChunk
from app.retriever import Retriever, _rrf_fuse


@pytest.fixture
def make_retriever(monkeypatch):
    """A retriever over passages a1 and a2 (in parent a), b1 (in parent b) and so on."""
    def make(*, dense: list[str], bm25: list[str], scores: dict[str, float]) -> Retriever:
        ids = sorted({*dense, *bm25})
        children = [ChildChunk(id=i, parent_id=i[0], chapter_index=1, chapter_number="1",
                               chapter_title="T", page=0, text=i) for i in ids]
        parents = [ParentChunk(id=p, chapter_index=1, chapter_number="1", chapter_title="T",
                               start_page=0, end_page=0, text=p, page_breaks=[(0, 0)]) for p in {i[0] for i in ids}]
        index = SimpleNamespace(
            by_id={c.id: c for c in children},
            dense_search=lambda query, k: [(i, 0.0) for i in dense],
            bm25_search=lambda query, k: [(i, 0.0) for i in bm25])
        reranker = SimpleNamespace(
            predict=lambda pairs: [scores.get(text, 0.0) for _, text in pairs])
        monkeypatch.setattr(retriever, "get_reranker", lambda: reranker)
        return Retriever(index, ChunkedBook(parents=parents, children=children))
    return make


def found(r: Retriever, **kwargs) -> list[str]:
    return [p.id for p in r.retrieve("question", **kwargs)]


def test_a_passage_both_searches_rank_well_beats_one_only_one_search_found():
    assert _rrf_fuse(["a", "b"], ["c", "b"])[0] == "b"


def test_the_reranker_cannot_drop_the_passage_meaning_search_put_first(make_retriever):
    """When its order was final, a low score here lost the right passage."""
    r = make_retriever(dense=list("abcdef"), bm25=[], scores=dict(zip("bcdef", range(9, 4, -1))))
    assert "a" in found(r, top_k=5)


def test_the_reranker_still_changes_the_order(make_retriever):
    r = make_retriever(dense=["a1", "b1", "c1"], bm25=[], scores={"b1": 9, "c1": 5, "a1": 1})
    assert found(r) == ["b", "a", "c"]


def test_two_matches_in_one_parent_give_it_once(make_retriever):
    r = make_retriever(dense=["a1", "a2", "b1"], bm25=["a2"], scores={})
    assert sorted(found(r)) == ["a", "b"]


def test_nothing_found_means_no_passages(make_retriever):
    assert found(make_retriever(dense=[], bm25=[], scores={})) == []
