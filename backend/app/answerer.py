"""Answers a question from the retrieved passages, with citations to chapter and
page (ADR 0005), piece by piece as Claude writes it (ADR 0012)."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

import anthropic
from anthropic.types import Message

from app import config
from app.chunker import ParentChunk

# The model starts its reply with one of these, so scope is read, not guessed.
_IN_SCOPE_TAG = "[ANSWERED]"
_OUT_OF_SCOPE_TAG = "[NOT_IN_BOOK]"

_SYSTEM = (
    "You answer questions about a book using ONLY the provided source passages.\n"
    "\n"
    "Begin your reply with a scope tag on its own, before anything else:\n"
    f"  - {_IN_SCOPE_TAG} if the passages actually contain the answer.\n"
    f"  - {_OUT_OF_SCOPE_TAG} if they do not — even if the topic is mentioned in "
    "passing but the specific answer is absent.\n"
    "\n"
    "After the tag, write the answer. Ground every claim in the sources and let "
    "the citation system attribute it. If out of scope, say plainly that the book "
    "does not cover it — never use outside knowledge or guess. Keep answers "
    "concise and direct; this answer will be read aloud, so avoid markdown, "
    "lists, and parenthetical citations in the prose. It is also shown on screen, "
    "so write commands and code exactly as the book does, never spelled out in words."
)


@dataclass
class Citation:
    """One quoted span and where it is in the book (pages are 0-based)."""

    quoted_text: str
    chapter_number: str
    chapter_title: str
    start_page: int
    end_page: int


@dataclass
class Answer:
    text: str
    citations: list[Citation] = field(default_factory=list)
    out_of_scope: bool = False


_NOTHING_FOUND = Answer(text="The book does not appear to cover that.", out_of_scope=True)


def stream_answer(question: str, passages: list[ParentChunk]) -> Iterator[str | Answer]:
    """Yield the answer's text as it is written, then the finished Answer.

    The finished text is the one to keep: if Claude declines part-way, it
    replaces what was already yielded. Closing the iterator stops Claude.
    """
    client = _client()
    if not passages:
        yield _NOTHING_FOUND.text
        yield _NOTHING_FOUND
        return

    started = False
    with client.messages.stream(**_request(question, passages)) as stream:
        for text in _without_tag(stream.text_stream):
            started = True
            yield text
        message = stream.get_final_message()

    answer = _to_answer(message, passages)
    if message.stop_reason == "refusal":
        yield f"\n\n{answer.text}" if started else answer.text
    yield answer


def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic(
        api_key=config.require_anthropic_key(), timeout=config.ANSWER_TIMEOUT)


def _request(question: str, passages: list[ParentChunk]) -> dict:
    """The Claude request: one citable document per passage, then the question."""
    documents = [
        {
            "type": "document",
            "source": {"type": "text", "media_type": "text/plain", "data": p.text},
            "title": _source_title(p),
            "citations": {"enabled": True},
        }
        for p in passages
    ]
    content = documents + [{"type": "text", "text": f"Question: {question}"}]
    return {
        "model": config.ANSWER_MODEL,
        "max_tokens": config.ANSWER_MAX_TOKENS,
        "system": _SYSTEM,
        "messages": [{"role": "user", "content": content}],
    }


def _to_answer(message: Message, passages: list[ParentChunk]) -> Answer:
    # Claude's safety checks declined; the reply may have no text to show or speak.
    if message.stop_reason == "refusal":
        return Answer(text="Sorry, I can't help with that question.")

    text_parts: list[str] = []
    citations: list[Citation] = []
    for block in message.content:
        if block.type != "text":
            continue
        text_parts.append(block.text)
        for cit in block.citations or []:
            p = passages[cit.document_index]
            citations.append(Citation(
                quoted_text=cit.cited_text,
                chapter_number=p.chapter_number,
                chapter_title=p.chapter_title,
                # The pages of the quote, not of the whole passage.
                start_page=page_at(p.page_breaks, cit.start_char_index),
                end_page=page_at(p.page_breaks, cit.end_char_index - 1),
            ))

    tag, text = _split_tag("".join(text_parts).strip())
    # An answer with citations did find something in the book, even if the model
    # tagged it as not covered because part of the question was missing.
    out_of_scope = tag == _OUT_OF_SCOPE_TAG and not citations
    return Answer(text=text, citations=citations, out_of_scope=out_of_scope)


def _split_tag(text: str) -> tuple[str, str]:
    """The scope tag ("" if missing) and the text after it."""
    for tag in (_IN_SCOPE_TAG, _OUT_OF_SCOPE_TAG):
        if text.startswith(tag):
            return tag, text[len(tag):].lstrip()
    return "", text


def _without_tag(pieces: Iterable[str]) -> Iterator[str]:
    """Drop the scope tag from streamed text, even when it arrives in parts."""
    held, started = "", False
    for piece in pieces:
        if started:
            yield piece
            continue
        held = (held + piece).lstrip()
        if _IN_SCOPE_TAG.startswith(held) or _OUT_OF_SCOPE_TAG.startswith(held):
            continue  # still could be a tag: wait for more
        _, held = _split_tag(held)
        if held:
            started = True
            yield held


def _source_title(p: ParentChunk) -> str:
    """The passage's title as Claude sees it, with pages counted from 1."""
    chapter = f"Chapter {p.chapter_number}: {p.chapter_title}" if p.chapter_number else p.chapter_title
    if p.start_page == p.end_page:
        return f"{chapter}, page {p.start_page + 1}"
    return f"{chapter}, pages {p.start_page + 1}–{p.end_page + 1}"


def page_at(page_breaks: list[tuple[int, int]], char_index: int) -> int:
    """The page (0-based) that a character of a parent chunk is on."""
    page = page_breaks[0][1]
    for offset, break_page in page_breaks:
        if offset > char_index:
            break
        page = break_page
    return page
