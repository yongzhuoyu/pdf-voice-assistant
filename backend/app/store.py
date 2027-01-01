"""Saves a book's chunks as JSON, so the paid context sentences are written once."""

from __future__ import annotations

import json
import string
from dataclasses import asdict
from pathlib import Path

from app.chunker import ChildChunk, ChunkedBook, ParentChunk


def save_chunks(chunked: ChunkedBook, path: Path) -> Path:
    """Write the chunks to `path`, replacing any earlier file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "parents": [asdict(p) for p in chunked.parents],
        "children": [asdict(c) for c in chunked.children],
    }
    # Write a temporary file, then swap it in: a crash can't leave half a file.
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return path


def load_chunks(path: Path) -> ChunkedBook:
    """Read chunks back; raises FileNotFoundError if they were never saved."""
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. This document's chunk store is missing or its "
            "indexing did not complete; re-upload the PDF to rebuild it."
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    parents = [ParentChunk(**p) for p in data["parents"]]
    children = [ChildChunk(**c) for c in data["children"]]
    return ChunkedBook(parents=parents, children=children)


def display_title(title: str) -> str:
    """"THE LAST CHAPTER" -> "The Last Chapter"; other titles keep their case."""
    # capwords, because str.title() would give "The Engineer'S Thumb".
    return string.capwords(title) if title.isupper() else title


def document_info(chunked: ChunkedBook) -> dict:
    """The chapter list, and a page count estimated from the last chunk.

    Chunks hold neither the book's title nor its exact page count;
    library.document_info_for() adds those.
    """
    chapters: dict[int, dict] = {}
    max_page = 0
    for p in chunked.parents:
        max_page = max(max_page, p.end_page)
        if p.chapter_index not in chapters:
            chapters[p.chapter_index] = {
                "number": p.chapter_number,
                "title": display_title(p.chapter_title),
            }
    ordered = [chapters[i] for i in sorted(chapters)]
    return {
        "chapters": ordered,
        "n_chapters": len(ordered),
        "n_pages": max_page + 1,  # end_page is 0-based
    }
