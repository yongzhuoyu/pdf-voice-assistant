"""Indexing jobs, with every pipeline stage stubbed."""

import threading
import time

from app import library


def test_books_are_indexed_one_at_a_time(monkeypatch, tmp_path):
    """Two at once would compete for the same per-minute API limits."""
    monkeypatch.setattr(library, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(library, "REGISTRY_PATH", tmp_path / "registry.json")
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
