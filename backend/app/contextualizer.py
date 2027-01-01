"""Contextual Retrieval: writes one sentence per child chunk saying what it is
about, so a passage cut out of its chapter can still be found (ADR 0002)."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

import anthropic

from app import config
from app.chunker import ChildChunk, ChunkedBook
from app.parser import ParsedBook

_SYSTEM = (
    "You situate a short excerpt within its chapter so it can be retrieved on "
    "its own. Given the full chapter and one excerpt from it, write a single "
    "concise sentence (under 30 words) that states who and what the excerpt is "
    "about — naming the people, place, and situation a reader would need to find "
    "this passage. Do not summarize the whole chapter. Output only the sentence, "
    "no preamble."
)


def _context_for_chunk(
    client: anthropic.Anthropic, chapter_title: str, chapter_text: str, chunk_text: str
) -> str:
    resp = client.messages.create(
        model=config.CONTEXT_MODEL,
        max_tokens=80,
        system=_SYSTEM,
        messages=[{
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": f"Chapter: {chapter_title}\n\n<chapter>\n{chapter_text}\n</chapter>",
                    # Everything up to here is cached; only the excerpt below varies.
                    "cache_control": {"type": "ephemeral"},
                },
                {
                    "type": "text",
                    "text": f"Excerpt to situate:\n<excerpt>\n{chunk_text}\n</excerpt>",
                },
            ],
        }],
    )
    return next((b.text for b in resp.content if b.type == "text"), "").strip()


def contextualize(
    book: ParsedBook,
    chunked: ChunkedBook,
    *,
    on_chunk: Callable[[int, int], None] | None = None,
    on_chapter: Callable[[], None] | None = None,
) -> None:
    """Fill in `child.context` for every child chunk that has none, in place.

    If a call fails for good, the error is raised once the calls already running
    have finished; the sentences written so far stay in `chunked`.

    `on_chunk(done, total)` is called after each one, from worker threads.
    `on_chapter()` is called after each chapter, when no call is running.
    """
    # One call that fails for good stops the whole book, so outlast a rate limit
    # (the SDK backs off between retries; its default is 2).
    client = anthropic.Anthropic(api_key=config.require_anthropic_key(), max_retries=8)
    chapter_text = {c.index: c.text for c in book.chapters}
    chapter_title = {c.index: c.title for c in book.chapters}

    missing = [c for c in chunked.children if not c.context]
    by_chapter: dict[int, list[ChildChunk]] = {}
    for c in missing:
        by_chapter.setdefault(c.chapter_index, []).append(c)

    total = len(chunked.children)
    done = total - len(missing)
    lock = threading.Lock()

    def run_one(child: ChildChunk) -> None:
        nonlocal done
        child.context = _context_for_chunk(
            client, chapter_title[child.chapter_index],
            chapter_text[child.chapter_index], child.text
        )
        with lock:
            done += 1
            finished = done
        if on_chunk:
            on_chunk(finished, total)

    # A cached chapter is readable only once the first response has started, so
    # send one excerpt alone before the rest or they would all pay full price.
    with ThreadPoolExecutor(max_workers=config.CONTEXT_CONCURRENCY) as pool:
        for ch_idx in sorted(by_chapter):
            first, *rest = by_chapter[ch_idx]
            run_one(first)
            list(pool.map(run_one, rest))  # list() waits, and raises any error
            if on_chapter:
                on_chapter()


def embedding_text(child: ChildChunk) -> str:
    """The text both indexes store: the context sentence, then the chunk."""
    if child.context:
        return f"{child.context}\n\n{child.text}"
    return child.text
