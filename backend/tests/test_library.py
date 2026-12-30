"""Indexing jobs, with every pipeline stage stubbed."""

import threading
import time
from types import SimpleNamespace

import pytest

from app import library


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
