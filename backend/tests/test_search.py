"""Search and display helpers that need no models or API keys."""

import threading
from concurrent.futures import ThreadPoolExecutor

from app import indexer
from app.chunker import ChildChunk, ChunkedBook, ParentChunk
from app.indexer import HybridIndex
from app.store import document_info


def _child(i: int, text: str) -> ChildChunk:
    return ChildChunk(id=f"c{i}", parent_id="p", chapter_index=1, chapter_number="1",
                      chapter_title="T", page=0, text=text)


def test_keyword_search_ignores_passages_sharing_no_word_with_the_question():
    index = HybridIndex([
        _child(1, "loops repeat a block of code"), _child(2, "a branch is a pointer"),
        _child(3, "strings hold text"), _child(4, "files store data"),
    ], document_id="book")
    assert [cid for cid, _ in index.bm25_search("branch", k=4)] == ["c2"]
    assert index.bm25_search("zebra", k=4) == []


def test_only_all_caps_titles_are_recased():
    def shown(title: str) -> str:
        parent = ParentChunk(id="p", chapter_index=1, chapter_number="", chapter_title=title,
                             start_page=0, end_page=0, text="x")
        return document_info(ChunkedBook(parents=[parent], children=[]))["chapters"][0]["title"]

    assert shown("Git and Other Systems") == "Git and Other Systems"
    assert shown("THE ENGINEER'S THUMB") == "The Engineer's Thumb"


def test_many_requests_can_open_the_database_at_once(monkeypatch, tmp_path):
    """Just after startup, the first few requests all open it together."""
    monkeypatch.setattr(indexer.config, "CHROMA_DIR", tmp_path)
    together = threading.Barrier(8)

    def open_database(_):
        together.wait()
        return indexer.chroma_client()

    with ThreadPoolExecutor(8) as pool:
        clients = list(pool.map(open_database, range(8)))
    assert all(client is clients[0] for client in clients)
