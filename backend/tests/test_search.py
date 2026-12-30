"""Search and display helpers that need no models or API keys."""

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
    ])
    assert [cid for cid, _ in index.bm25_search("branch", k=4)] == ["c2"]
    assert index.bm25_search("zebra", k=4) == []


def test_only_all_caps_titles_are_recased():
    def shown(title: str) -> str:
        parent = ParentChunk(id="p", chapter_index=1, chapter_number="", chapter_title=title,
                             start_page=0, end_page=0, text="x")
        return document_info(ChunkedBook(parents=[parent], children=[]))["chapters"][0]["title"]

    assert shown("Git and Other Systems") == "Git and Other Systems"
    assert shown("THE ENGINEER'S THUMB") == "The Engineer's Thumb"
