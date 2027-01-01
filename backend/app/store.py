"""Saves data as JSON files, including each book's chunks."""

from __future__ import annotations

import json
import string
from dataclasses import asdict
from pathlib import Path

from app.chunker import ChildChunk, ChunkedBook, ParentChunk


def write_json(path: Path, data: dict) -> None:
    """Replace a JSON file in one step, so a crash can't leave half a file."""
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def save_chunks(chunked: ChunkedBook, path: Path) -> None:
    """Write the chunks with their context sentences, which cost money to make."""
    write_json(path, {
        "parents": [asdict(p) for p in chunked.parents],
        "children": [asdict(c) for c in chunked.children],
    })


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
