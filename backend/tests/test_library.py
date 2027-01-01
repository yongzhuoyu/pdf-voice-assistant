"""Indexing jobs, with every pipeline stage stubbed."""

import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import contextualizer, library
from app.chunker import ChildChunk, ChunkedBook


@pytest.fixture(autouse=True)
def temporary_library(monkeypatch, tmp_path):
    monkeypatch.setattr(library, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(library, "REGISTRY_PATH", tmp_path / "registry.json")


def test_books_are_indexed_one_at_a_time(monkeypatch):
    """Two at once would compete for the same per-minute API limits."""
    running, most_at_once = 0, 0

    def slow_first_stage(model):
        nonlocal running, most_at_once
        running += 1
        most_at_once = max(most_at_once, running)
        time.sleep(0.1)
        running -= 1
        raise RuntimeError("stop here")

    monkeypatch.setattr(library, "get_embedder", slow_first_stage)
    ids = [library.create_document(b"pdf %d" % i, "book.pdf") for i in range(3)]
    jobs = [threading.Thread(target=library.build_document, args=(i,)) for i in ids]
    for job in jobs:
        job.start()
    for job in jobs:
        job.join()
    assert most_at_once == 1
    assert all(library.get_document(i).status == library.STATUS_FAILED for i in ids)


def test_retrying_a_failed_book_reuses_the_paid_context_sentences(monkeypatch, plain_pdf):
    paid_calls = []

    def contextualize(book, chunked, **_):
        paid_calls.append(len(chunked.children))
        for child in chunked.children:
            child.context = "A context sentence."

    def limit_reached(*_, **__):
        raise RuntimeError("limit reached")

    indexed = []
    ready_embedder = SimpleNamespace(embed_question=lambda text: [1.0])
    monkeypatch.setattr(library, "get_embedder", lambda model: ready_embedder)
    monkeypatch.setattr(library, "contextualize", contextualize)
    monkeypatch.setattr(library, "generate_starter_questions", lambda *_: ["Why?"])
    monkeypatch.setattr(library, "build_index", limit_reached)

    pdf = plain_pdf.read_bytes()
    doc_id = library.create_document(pdf, "book.pdf")
    library.build_document(doc_id)
    assert library.get_document(doc_id).status == library.STATUS_FAILED

    monkeypatch.setattr(library, "build_index", lambda chunked, **_: indexed.append(chunked))
    assert library.create_document(pdf, "book.pdf") == doc_id  # the same book, not a copy
    record = library.get_document(doc_id)
    assert (record.status, record.error) == (library.STATUS_INDEXING, "")
    library.build_document(doc_id)

    assert library.get_document(doc_id).status == library.STATUS_READY
    assert len(paid_calls) == 1
    assert all(child.context == "A context sentence." for child in indexed[0].children)


@pytest.fixture
def ask_claude(monkeypatch):
    """Runs the real contextualizer; the test sets `reply(excerpt)` to answer it."""
    stub = SimpleNamespace(reply=lambda excerpt: "A context sentence.")
    usage = SimpleNamespace(input_tokens=1, cache_read_input_tokens=0,
                            cache_creation_input_tokens=0)
    monkeypatch.setattr(contextualizer, "_context_for_chunk",
                        lambda client, title, chapter, excerpt: (stub.reply(excerpt), usage))
    monkeypatch.setattr(library.config, "ANTHROPIC_API_KEY", "test-key")
    ready_embedder = SimpleNamespace(embed_question=lambda text: [1.0])
    monkeypatch.setattr(library, "get_embedder", lambda model: ready_embedder)
    monkeypatch.setattr(library, "generate_starter_questions", lambda *_: ["Why?"])
    monkeypatch.setattr(library, "build_index", lambda *_, **__: None)
    return stub


def _saved_children(doc_id: str) -> list[ChildChunk]:
    return library.load_chunks(library.DOCS_DIR / doc_id / "chunks.json").children


def test_a_failed_call_keeps_the_finished_sentences_for_the_retry(ask_claude, test_pdf):
    answered = []

    def fail_in_chapter_two(excerpt):
        if "Chapter 2 sentence 40 " in excerpt:
            raise RuntimeError("Claude is overloaded")
        answered.append(excerpt)
        return "A context sentence."

    ask_claude.reply = fail_in_chapter_two
    pdf = test_pdf.read_bytes()
    doc_id = library.create_document(pdf, "book.pdf")
    library.build_document(doc_id)

    record = library.get_document(doc_id)
    assert (record.status, record.error) == (library.STATUS_FAILED, "Claude is overloaded")
    saved = _saved_children(doc_id)
    finished = [c.text for c in saved if c.context]
    unfinished = [c.text for c in saved if not c.context]
    assert sorted(finished) == sorted(answered)
    assert any("Chapter 2 " in text for text in finished)  # the chapter that failed
    assert unfinished

    asked_again = []
    ask_claude.reply = lambda excerpt: asked_again.append(excerpt) or "A later sentence."
    assert library.create_document(pdf, "book.pdf") == doc_id
    library.build_document(doc_id)

    assert library.get_document(doc_id).status == library.STATUS_READY
    assert sorted(asked_again) == sorted(unfinished)
    assert all(c.context for c in _saved_children(doc_id))


def test_each_chapter_is_saved_before_the_next_one_starts(ask_claude, test_pdf):
    """So a server restart loses only the chapter in progress."""
    on_disk = []

    def look_at_disk(excerpt):
        if "Chapter 2 sentence 1 " in excerpt:
            on_disk.extend(_saved_children(doc_id))
        return "A context sentence."

    ask_claude.reply = look_at_disk
    doc_id = library.create_document(test_pdf.read_bytes(), "book.pdf")
    library.build_document(doc_id)

    assert library.get_document(doc_id).error == ""
    assert {c.chapter_index for c in on_disk if c.context} == {1}
    assert all(c.context for c in on_disk if c.chapter_index == 1)


def test_an_interrupted_save_keeps_the_previous_file(monkeypatch, tmp_path):
    """Half a file would make every retry of that book fail."""
    child = ChildChunk(id="c1", parent_id="p1", chapter_index=1, chapter_number="1",
                       chapter_title="T", page=0, text="loops", context="Paid for.")
    chunked = ChunkedBook(parents=[], children=[child])
    path = tmp_path / "chunks.json"
    library.save_chunks(chunked, path)

    def stop_halfway(self, text, **_):
        self.write_bytes(text[:len(text) // 2].encode())
        raise KeyboardInterrupt

    monkeypatch.setattr(Path, "write_text", stop_halfway)
    with pytest.raises(KeyboardInterrupt):
        library.save_chunks(chunked, path)
    assert library.load_chunks(path).children == [child]
