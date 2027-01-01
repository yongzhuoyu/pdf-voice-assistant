"""Contextualizer tests with a stub in place of the Claude API."""

import threading
import time
from types import SimpleNamespace

import pytest

from app import contextualizer
from app.chunker import ChildChunk, ChunkedBook
from app.parser import Chapter, ParsedBook

BOOK = ParsedBook(title="Book", n_pages=1, structure="outline", chapters=[
    Chapter(number="", index=i, title=f"Chapter {i}", start_page=0,
            page_texts=[(0, f"text of {i}")]) for i in (1, 2)])


def _child(chapter: int, n: int) -> ChildChunk:
    return ChildChunk(id=f"ch{chapter:02}-p01-c{n:02}", parent_id=f"ch{chapter:02}-p01",
                      chapter_index=chapter, chapter_number="", chapter_title="",
                      page=0, text=f"excerpt {chapter}.{n}")


@pytest.fixture
def events(monkeypatch) -> list[tuple[str, str]]:
    """Stubs Claude; lists the start and end of each call with its chapter prompt."""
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
    return events


def _assert_first_call_finished_alone(events, title: str, n_calls: int) -> None:
    kinds = [kind for kind, chapter in events if title in chapter]
    assert kinds[:2] == ["start", "end"]
    assert kinds.count("end") == n_calls


def test_first_call_of_each_chapter_finishes_before_the_others_start(events):
    # The others can only reuse the cached chapter once that call has answered.
    children = [_child(chapter, n) for chapter in (1, 2) for n in (1, 2, 3, 4)]

    contextualizer.contextualize(
        BOOK, ChunkedBook(parents=[], children=children), progress=False)

    for title in ("Chapter 1", "Chapter 2"):
        _assert_first_call_finished_alone(events, title, n_calls=4)
    assert all(child.text in child.context for child in children)


def test_only_passages_without_a_context_are_sent(events):
    """A retry: chapter 1 is finished, and chapter 2 has its first passage only."""
    children = [_child(chapter, n) for chapter in (1, 2) for n in (1, 2, 3, 4)]
    for child in children[:5]:
        child.context = "Written earlier."
    counts = []

    contextualizer.contextualize(
        BOOK, ChunkedBook(parents=[], children=children), progress=False,
        on_chunk=lambda done, total: counts.append((done, total)))

    assert not any("Chapter 1" in chapter for _, chapter in events)
    _assert_first_call_finished_alone(events, "Chapter 2", n_calls=3)
    assert all(child.context == "Written earlier." for child in children[:5])
    assert all(child.text in child.context for child in children[5:])
    assert sorted(counts) == [(6, 8), (7, 8), (8, 8)]
