"""Splits each chapter into parent chunks (context for the answer) and smaller
child chunks (what retrieval matches), each tagged with its pages."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app import config
from app.parser import Chapter, ParsedBook

# A rule of thumb for English, used only to size chunks.
_TOKENS_PER_WORD = 1.3


@dataclass
class ParentChunk:
    id: str  # e.g. "ch07-p02"
    chapter_index: int
    chapter_number: str
    chapter_title: str
    start_page: int  # 0-based, like Chapter
    end_page: int
    text: str
    # (character offset in text, page) wherever a new page begins in the text.
    page_breaks: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class ChildChunk:
    id: str  # e.g. "ch07-p02-c03"
    parent_id: str
    chapter_index: int
    chapter_number: str
    chapter_title: str
    page: int  # 0-based page the chunk starts on
    text: str
    context: str = ""  # situating sentence, filled in by the contextualizer


@dataclass
class ChunkedBook:
    parents: list[ParentChunk]
    children: list[ChildChunk]


def chunk_book(book: ParsedBook) -> ChunkedBook:
    """Split every chapter into parents of ~PARENT_CHUNK_TOKENS and children of
    ~CHILD_CHUNK_TOKENS, cut on sentence boundaries."""
    parents: list[ParentChunk] = []
    children: list[ChildChunk] = []

    for ch in book.chapters:
        words, word_pages = _words_with_pages(ch)
        sentences = _split_sentences(" ".join(words))
        # first_word[i] is the position of sentence i's first word in `words`.
        first_word = [0]
        for sentence in sentences:
            first_word.append(first_word[-1] + len(sentence.split()))

        for p_i, (p_start, p_end) in enumerate(_pack(sentences, config.PARENT_CHUNK_TOKENS), 1):
            parent_id = f"ch{ch.index:02d}-p{p_i:02d}"
            breaks = _page_breaks(words, word_pages, first_word[p_start], first_word[p_end])
            parents.append(ParentChunk(
                id=parent_id, chapter_index=ch.index, chapter_number=ch.number,
                chapter_title=ch.title, start_page=breaks[0][1], end_page=breaks[-1][1],
                text=" ".join(sentences[p_start:p_end]), page_breaks=breaks,
            ))

            parent_sentences = sentences[p_start:p_end]
            for c_i, (c_start, c_end) in enumerate(
                _pack(parent_sentences, config.CHILD_CHUNK_TOKENS), 1
            ):
                children.append(ChildChunk(
                    id=f"{parent_id}-c{c_i:02d}", parent_id=parent_id,
                    chapter_index=ch.index, chapter_number=ch.number,
                    chapter_title=ch.title,
                    page=word_pages[first_word[p_start + c_start]],
                    text=" ".join(parent_sentences[c_start:c_end]),
                ))

    return ChunkedBook(parents=parents, children=children)


def _words_with_pages(chapter: Chapter) -> tuple[list[str], list[int]]:
    """Every word of the chapter in order, and the page each word is on."""
    words: list[str] = []
    pages: list[int] = []
    for page, text in chapter.page_texts:
        page_words = text.split()
        words.extend(page_words)
        pages.extend([page] * len(page_words))
    return words, pages


def _page_breaks(words: list[str], word_pages: list[int], start: int, end: int
                 ) -> list[tuple[int, int]]:
    """Where each page begins in " ".join(words[start:end]), as (offset, page)."""
    breaks: list[tuple[int, int]] = []
    offset = 0
    for i in range(start, end):
        if not breaks or word_pages[i] != breaks[-1][1]:
            breaks.append((offset, word_pages[i]))
        offset += len(words[i]) + 1
    return breaks


def _approx_tokens(text: str) -> int:
    return int(len(text.split()) * _TOKENS_PER_WORD)


def _split_sentences(text: str) -> list[str]:
    """Split after . ! ? or a closing quote; abbreviations may split early,
    which only moves a chunk boundary."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    return [s for s in re.split(r"(?<=[.!?”\"])\s+", text) if s]


def _pack(sentences: list[str], max_tokens: int) -> list[tuple[int, int]]:
    """Group consecutive sentences up to max_tokens; returns (start, end)
    sentence index ranges, end exclusive. A longer sentence gets its own group."""
    ranges: list[tuple[int, int]] = []
    start, tokens = 0, 0
    for i, sentence in enumerate(sentences):
        sentence_tokens = _approx_tokens(sentence)
        if i > start and tokens + sentence_tokens > max_tokens:
            ranges.append((start, i))
            start, tokens = i, 0
        tokens += sentence_tokens
    if sentences:
        ranges.append((start, len(sentences)))
    return ranges
