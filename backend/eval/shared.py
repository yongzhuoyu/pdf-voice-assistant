"""What both evaluations need: the questions, the indexed books and a cache."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Callable

from app import config, library
from app.chunker import ChunkedBook
from app.embedder import Embedder
from app.retriever import Retriever

EVAL_DIR = Path(__file__).resolve().parent
CACHE_DIR = EVAL_DIR / ".cache"
# Deleted when the program ends.
_snapshot = tempfile.TemporaryDirectory()


class Cache:
    """A JSON file of results that cost money or quota, so a re-run is free."""

    def __init__(self, name: str):
        self._path = CACHE_DIR / f"{name}.json"
        self._lock = threading.Lock()
        self._data = json.loads(self._path.read_text()) if self._path.exists() else {}

    def get_or_make(self, key: str, make: Callable[[], object]):
        """The saved value for a key, or make() saved for next time."""
        key = hashlib.sha256(key.encode()).hexdigest()[:24]
        if key not in self._data:
            value = make()
            with self._lock:
                self._data[key] = value
                CACHE_DIR.mkdir(exist_ok=True)
                self._path.write_text(json.dumps(self._data))
        return self._data[key]


class CachedEmbedder:
    """Embeds each question once, because Gemini's free tier counts every text."""

    def __init__(self, embedder: Embedder, model: str, cache: Cache):
        self._embedder = embedder
        self._model = model
        self._cache = cache

    def embed_question(self, text: str) -> list[float]:
        return self._cache.get_or_make(
            f"{self._model}\n{text}", lambda: list(self._embedder.embed_question(text)))


def load_questions(name: str = "qa_set.json") -> tuple[dict, list[dict]]:
    """The books and the questions in one of the question files."""
    data = json.loads((EVAL_DIR / name).read_text(encoding="utf-8"))
    return data["books"], data["items"]


def load_retrievers(books: dict) -> dict[str, Retriever]:
    """The app's own retriever for each book.

    Chroma changes its files even when it only reads, so this opens a copy.
    """
    snapshot = Path(_snapshot.name) / "chroma"
    shutil.copytree(config.CHROMA_DIR, snapshot)
    config.CHROMA_DIR = snapshot

    vectors = Cache("question_vectors")
    retrievers = {}
    for name, book in books.items():
        chunked, index = library.load_document(book["document_id"])
        _check_chunks(name, chunked, book["chunks_hash"])
        index._embedder = CachedEmbedder(index._embedder, config.EMBED_MODEL, vectors)
        retrievers[name] = Retriever(index, chunked)
    return retrievers


def _check_chunks(name: str, chunked: ChunkedBook, expected: str) -> None:
    # The labels are passage ids, which point elsewhere if the book is cut again.
    text = "".join(c.id + c.text for c in chunked.children)
    if hashlib.sha256(text.encode()).hexdigest()[:16] != expected:
        raise SystemExit(f"The {name} book has been cut differently since it was labelled.")
