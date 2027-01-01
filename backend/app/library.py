"""The library of uploaded books: their records, files and background indexing.

data/docs/registry.json     every book and its indexing status
data/docs/<id>/source.pdf   the uploaded PDF
data/docs/<id>/chunks.json  its chunks and their context sentences
Chroma collection doc_<id>  its vectors
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from app import config
from app.chunker import ChunkedBook, chunk_book
from app.contextualizer import contextualize
from app.embedder import get_embedder
from app.indexer import build_index, chroma_client, load_index
from app.parser import ParsedBook, parse_pdf
from app.store import document_info, load_chunks, save_chunks
from app.suggestions import generate_starter_questions

_log = logging.getLogger(__name__)

DOCS_DIR = config.DATA_DIR / "docs"
REGISTRY_PATH = DOCS_DIR / "registry.json"

STATUS_INDEXING = "indexing"
STATUS_READY = "ready"
STATUS_FAILED = "failed"


@dataclass
class DocumentRecord:
    id: str
    title: str
    status: str
    n_chapters: int = 0
    n_pages: int = 0
    progress: float = 0.0          # 0 to 1
    stage: str = ""                # current step, shown to the user
    error: str = ""
    questions: list = field(default_factory=list)  # starter questions
    content_hash: str = ""         # sha256 of the PDF, for duplicate detection
    created_at: float = field(default_factory=time.time)


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", Path(name).stem.lower()).strip("-")
    return base or "book"


def _doc_dir(doc_id: str) -> Path:
    return DOCS_DIR / doc_id


# Hold this while loading, changing and saving the registry. Each save rewrites
# the whole file, so an indexing thread could otherwise erase a new upload.
_registry_lock = threading.RLock()


def _load_registry() -> dict[str, DocumentRecord]:
    if not REGISTRY_PATH.exists():
        return {}
    raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    return {k: DocumentRecord(**v) for k, v in raw.items()}


def _save_registry(reg: dict[str, DocumentRecord]) -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    serializable = {k: vars(v) for k, v in reg.items()}
    # Write a temporary file, then swap it in: a crash can't leave half a file.
    tmp = REGISTRY_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(serializable, indent=2), encoding="utf-8")
    tmp.replace(REGISTRY_PATH)


def list_documents() -> list[DocumentRecord]:
    """All documents, newest first."""
    reg = _load_registry()
    return sorted(reg.values(), key=lambda d: d.created_at, reverse=True)


def get_document(doc_id: str) -> DocumentRecord | None:
    return _load_registry().get(doc_id)


def update_record(doc_id: str, **changes) -> None:
    """Change fields of a document's record; does nothing if it was deleted."""
    with _registry_lock:
        reg = _load_registry()
        rec = reg.get(doc_id)
        if not rec:
            return
        for k, v in changes.items():
            setattr(rec, k, v)
        reg[doc_id] = rec
        _save_registry(reg)


def find_by_content_hash(content_hash: str) -> DocumentRecord | None:
    """Return the ready or indexing document with the same PDF content, if any."""
    for rec in _load_registry().values():
        if rec.content_hash == content_hash and rec.status != STATUS_FAILED:
            return rec
    return None


def delete_document(doc_id: str) -> bool:
    """Remove a document's record, files and vectors; False if it did not exist."""
    with _registry_lock:
        reg = _load_registry()
        if doc_id not in reg:
            return False
        del reg[doc_id]
        _save_registry(reg)
    try:
        chroma_client().delete_collection(f"doc_{doc_id}")
    except Exception:  # a book that failed early has no collection
        pass
    ddir = _doc_dir(doc_id)
    if ddir.exists():
        shutil.rmtree(ddir, ignore_errors=True)
    return True


def create_document(pdf_bytes: bytes, filename: str, title: str | None = None) -> str:
    """Save a PDF and register it; returns its id. build_document() indexes it.

    A PDF whose indexing failed before keeps its id, so the retry can reuse the
    work already saved.
    """
    content_hash = hashlib.sha256(pdf_bytes).hexdigest()
    for rec in list_documents():
        if rec.content_hash == content_hash and rec.status == STATUS_FAILED:
            update_record(rec.id, status=STATUS_INDEXING, stage="queued", progress=0.0, error="")
            return rec.id

    doc_id = f"{_slugify(filename)}-{uuid.uuid4().hex[:8]}"
    ddir = _doc_dir(doc_id)
    ddir.mkdir(parents=True, exist_ok=True)
    (ddir / "source.pdf").write_bytes(pdf_bytes)

    # Used unless the PDF names its own title: "the_red_room.pdf" -> "The Red Room".
    nice_name = Path(filename).stem.replace("_", " ").replace("-", " ").strip().title()

    with _registry_lock:
        reg = _load_registry()
        reg[doc_id] = DocumentRecord(
            id=doc_id,
            title=title or nice_name or "Untitled Document",
            status=STATUS_INDEXING,
            stage="queued",
            content_hash=content_hash,
        )
        _save_registry(reg)
    return doc_id


# Two books at once would compete for the same per-minute API limits.
_indexing_slot = threading.Lock()


def build_document(doc_id: str, on_progress: Callable[[str, float], None] | None = None) -> None:
    """Index a document, waiting for any other book to finish first.

    Slow, so run it in a background thread. Errors are not raised: the record is
    marked failed, with the message.
    """
    with _indexing_slot:
        _build_document(doc_id, on_progress)


def _build_document(doc_id: str, on_progress: Callable[[str, float], None] | None) -> None:
    ddir = _doc_dir(doc_id)
    pdf_path = ddir / "source.pdf"

    def progress(stage: str, frac: float):
        update_record(doc_id, stage=stage, progress=round(frac, 3))
        if on_progress:
            on_progress(stage, frac)

    # The file is now called source.pdf, so its name can't supply a title.
    rec = get_document(doc_id)
    fallback_title = rec.title if rec else None

    # Readers see the stage names, so keep them free of jargon.
    try:
        progress("Reading the book", 0.05)
        # A missing or wrong key should fail now, not after the paid Claude calls.
        get_embedder(config.EMBED_MODEL).embed_question("test")
        book = parse_pdf(pdf_path, fallback_title=fallback_title)

        progress("Reading the book", 0.15)
        chunked = chunk_book(book)

        chunks_path = ddir / "chunks.json"
        _restore_saved_contexts(chunked, chunks_path)
        if not all(child.context for child in chunked.children):
            progress("Studying the text", 0.25)
            _contextualize_and_save(book, chunked, chunks_path, progress)

        def on_embedded(done: int, total: int):
            progress(f"Preparing search ({done}/{total} passages)", 0.9 + 0.08 * done / total)

        progress("Preparing search", 0.9)
        build_index(chunked, document_id=doc_id, on_progress=on_embedded)

        questions = generate_starter_questions(book.title, chunked)

        info = document_info_for(doc_id, chunked, book.title, book.n_pages)
        update_record(
            doc_id,
            status=STATUS_READY,
            stage="ready",
            progress=1.0,
            title=book.title,
            n_chapters=info["n_chapters"],
            n_pages=info["n_pages"],
            questions=questions,
        )
    except Exception as e:  # noqa: BLE001 — show any failure to the user
        _log.exception("Indexing %s failed", doc_id)
        update_record(doc_id, status=STATUS_FAILED, stage="failed", error=str(e))


def recover_orphaned_jobs() -> None:
    """Mark books still 'indexing' as failed; call this once, at startup.

    Their threads died with the old server, so they would never finish.
    """
    with _registry_lock:
        reg = _load_registry()
        changed = False
        for rec in reg.values():
            if rec.status == STATUS_INDEXING:
                rec.status = STATUS_FAILED
                rec.stage = "failed"
                rec.error = "indexing was interrupted by a server restart"
                changed = True
        if changed:
            _save_registry(reg)


def load_document(doc_id: str):
    """A ready document's chunks and search index."""
    chunked = load_chunks(_doc_dir(doc_id) / "chunks.json")
    index = load_index(chunked, document_id=doc_id)
    return chunked, index


def document_info_for(doc_id: str, chunked, title: str, n_pages: int) -> dict:
    """A document's title, chapters and page count."""
    info = document_info(chunked)
    info["title"] = title
    info["n_pages"] = n_pages
    return info


def _restore_saved_contexts(chunked: ChunkedBook, path: Path) -> None:
    """Copy in the context sentences an earlier attempt paid for, if any.

    They are ignored if the book is now cut into different passages.
    """
    if not path.exists():
        return
    saved = load_chunks(path).children
    if [c.text for c in saved] != [c.text for c in chunked.children]:
        return
    for child, old in zip(chunked.children, saved):
        child.context = old.context


def _contextualize_and_save(
    book: ParsedBook, chunked: ChunkedBook, path: Path, progress: Callable[[str, float], None]
) -> None:
    """Write the missing context sentences, saving those finished if a call fails."""
    def on_chunk(done: int, total: int) -> None:
        if done % 5 == 0 or done == total:  # each update rewrites the registry
            progress(f"Studying the text ({done}/{total} passages)", 0.25 + 0.65 * done / total)

    def save() -> None:
        save_chunks(chunked, path)

    try:
        # Saving after each chapter limits what a server restart can lose.
        contextualize(book, chunked, progress=False, on_chunk=on_chunk, on_chapter=save)
    finally:
        save()  # a chapter that failed part-way has finished sentences too
