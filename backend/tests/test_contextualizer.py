"""Contextualizer test with a stub in place of the Claude API."""

import threading
import time
from types import SimpleNamespace

from app import contextualizer
from app.chunker import ChildChunk, ChunkedBook
from app.parser import Chapter, ParsedBook


def _child(chapter: int, n: int) -> ChildChunk:
    return ChildChunk(id=f"ch{chapter:02}-p01-c{n:02}", parent_id=f"ch{chapter:02}-p01",
                      chapter_index=chapter, chapter_number="", chapter_title="",
                      page=0, text=f"excerpt {chapter}.{n}")


def test_first_call_of_each_chapter_finishes_before_the_others_start(monkeypatch):
    # The others can only reuse the cached chapter once that call has answered.
    events: list[tuple[str, str]] = []
    lock = threading.Lock()

    def create(**kwargs):
        chapter, excerpt = (block["text"] for block in kwargs["messages"][0]["content"])
        with lock:
            events.append(("start", chapter))
        time.sleep(0.02)
        with lock:
            events.append(("end", chapter))
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=f"About {excerpt}")],
            usage=SimpleNamespace(input_tokens=1, cache_read_input_tokens=0,
                                  cache_creation_input_tokens=0),
        )

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    monkeypatch.setattr(contextualizer.anthropic, "Anthropic", lambda **_: client)
    monkeypatch.setattr(contextualizer.config, "require_anthropic_key", lambda: "test-key")
    book = ParsedBook(title="Book", n_pages=1, structure="outline", chapters=[
        Chapter(number="", index=i, title=f"Chapter {i}", start_page=0,
                page_texts=[(0, f"text of {i}")]) for i in (1, 2)])
    children = [_child(chapter, n) for chapter in (1, 2) for n in (1, 2, 3, 4)]

    contextualizer.contextualize(
        book, ChunkedBook(parents=[], children=children), progress=False)

    for title in ("Chapter 1", "Chapter 2"):
        kinds = [kind for kind, chapter in events if title in chapter]
        assert kinds[:2] == ["start", "end"]
        assert kinds.count("end") == 4
    assert all(child.text in child.context for child in children)
