"""
Chunker tests — verify the parent-child invariants the retriever relies on:
every child links to a real parent, chunk sizes land near target, and each
child's cited page falls inside its chapter's page range.
"""

import re

from app import config
from app.chunker import _approx_tokens, _pack, _split_sentences, chunk_book
from app.parser import Chapter, ParsedBook


def test_every_child_links_to_a_real_parent(chunked):
    parent_ids = {p.id for p in chunked.parents}
    assert all(c.parent_id in parent_ids for c in chunked.children)
    # And every parent has at least one child.
    used = {c.parent_id for c in chunked.children}
    assert used == parent_ids


def test_child_pages_within_chapter_ranges(book, chunked):
    ranges = {c.index: (c.start_page, c.end_page) for c in book.chapters}
    for c in chunked.children:
        lo, hi = ranges[c.chapter_index]
        assert lo <= c.page <= hi, f"{c.id} page {c.page} outside {lo}-{hi}"


def test_chunk_sizes_near_target(chunked):
    # Allow generous slack — packing is greedy on sentence edges, not exact.
    child_tokens = [_approx_tokens(c.text) for c in chunked.children]
    parent_tokens = [_approx_tokens(p.text) for p in chunked.parents]
    # No child should blow far past the child target (one big sentence aside).
    assert max(child_tokens) <= config.CHILD_CHUNK_TOKENS * 1.5
    assert max(parent_tokens) <= config.PARENT_CHUNK_TOKENS * 1.5


def test_pack_respects_max_tokens():
    sents = ["word " * 50, "word " * 50, "word " * 50]  # ~65 tokens each
    packed = _pack([s.strip() for s in sents], max_tokens=100)
    # Each 65-token sentence; two would exceed 100, so expect one per chunk.
    assert len(packed) == 3


def test_sentence_splitter_keeps_terminators():
    sents = _split_sentences('He said, "Watch." Then he left! Did he? Yes.')
    assert sents[0].endswith('"') or sents[0].endswith(".")
    assert len(sents) == 4


def test_ids_are_unique(chunked):
    cids = [c.id for c in chunked.children]
    pids = [p.id for p in chunked.parents]
    assert len(cids) == len(set(cids))
    assert len(pids) == len(set(pids))


def _wrapped_book(n_pages: int = 4, sentences_per_page: int = 12) -> ParsedBook:
    """A chapter whose words name their page ("p2w5"), with a line break every
    few words, as pypdf returns real pages. The same sentence also repeats on
    every page, so a text search would match the first page."""
    page_texts = []
    for page in range(n_pages):
        sentences = [
            " ".join(f"p{page}w{s}x{w}" for w in range(9)) + "." for s in range(sentences_per_page)
        ]
        sentences.append("This line repeats on every page.")
        words = " ".join(sentences).split(" ")
        lines = [" ".join(words[i:i + 7]) for i in range(0, len(words), 7)]
        page_texts.append((page, "\n".join(lines)))
    chapter = Chapter(number="1", index=1, title="Wrapped", start_page=0,
                      end_page=n_pages - 1, page_texts=page_texts)
    return ParsedBook(title="Wrapped", chapters=[chapter], n_pages=n_pages, structure="outline")


def _page_of_word(word: str) -> int | None:
    match = re.match(r"p(\d+)w", word)
    return int(match.group(1)) if match else None


def test_cited_pages_match_where_the_text_is(monkeypatch):
    monkeypatch.setattr(config, "PARENT_CHUNK_TOKENS", 120)
    monkeypatch.setattr(config, "CHILD_CHUNK_TOKENS", 40)
    chunked = chunk_book(_wrapped_book())

    for child in chunked.children:
        pages = [p for p in map(_page_of_word, child.text.split()) if p is not None]
        assert child.page == pages[0], f"{child.id} cites {child.page}: {child.text[:40]}"
    for parent in chunked.parents:
        pages = [p for p in map(_page_of_word, parent.text.split()) if p is not None]
        assert (parent.start_page, parent.end_page) == (pages[0], pages[-1]), parent.id
        for offset, page in parent.page_breaks:
            assert _page_of_word(parent.text[offset:].split()[0]) == page, parent.id
