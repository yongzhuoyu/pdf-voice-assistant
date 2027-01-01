"""Writes the starter questions ("Try asking") shown for each book."""

from __future__ import annotations

import json
import logging

import anthropic

from app import config
from app.chunker import ChunkedBook

_log = logging.getLogger(__name__)

_SYSTEM = (
    "You write sample questions a reader might ask about a book, to seed a "
    "question-answering interface. Given excerpts from the book, output 4 short, "
    "specific questions that are clearly answerable from this book's content. "
    "Vary them across different parts of the book. Each under 12 words. "
    "Respond ONLY with a JSON array of 4 strings, nothing else."
)

# Used when Claude cannot be asked; these suit any book.
_FALLBACK = [
    "What is this book about?",
    "Summarize the opening.",
    "Who or what does it focus on?",
    "What happens first?",
]


def generate_starter_questions(book_title: str, chunked: ChunkedBook) -> list[str]:
    """Three or four questions about this book, from one cheap Claude call.

    Returns general questions on any error, so this never fails the indexing.
    """
    try:
        questions = _ask_claude(book_title, chunked)
    except Exception:
        _log.warning("Could not write starter questions", exc_info=True)
        return _FALLBACK
    return questions if len(questions) >= 3 else _FALLBACK


def _ask_claude(book_title: str, chunked: ChunkedBook) -> list[str]:
    # About six passages spread across the book, not the whole text.
    step = max(1, len(chunked.parents) // 6)
    excerpts = "\n\n---\n\n".join(p.text[:600] for p in chunked.parents[::step][:6])

    client = anthropic.Anthropic(api_key=config.require_anthropic_key())
    resp = client.messages.create(
        model=config.CONTEXT_MODEL,
        max_tokens=300,
        system=_SYSTEM,
        messages=[{
            "role": "user",
            "content": f"Book: {book_title}\n\nExcerpts:\n{excerpts}",
        }],
    )
    text = next(b.text for b in resp.content if b.type == "text")
    # The array may come wrapped in prose or a code fence.
    questions = json.loads(text[text.index("["):text.rindex("]") + 1])
    return [str(q).strip() for q in questions][:4]
