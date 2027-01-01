"""Writes the starter questions ("Try asking") shown for each book."""

from __future__ import annotations

import json

import anthropic

from app import config
from app.chunker import ChunkedBook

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
    if not config.ANTHROPIC_API_KEY:
        return _FALLBACK

    parents = chunked.parents
    if not parents:
        return _FALLBACK
    # About six passages spread across the book, not the whole text.
    step = max(1, len(parents) // 6)
    sample = parents[::step][:6]
    excerpts = "\n\n---\n\n".join(p.text[:600] for p in sample)

    try:
        client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        resp = client.messages.create(
            model=config.CONTEXT_MODEL,
            max_tokens=300,
            system=_SYSTEM,
            messages=[{
                "role": "user",
                "content": f"Book: {book_title}\n\nExcerpts:\n{excerpts}",
            }],
        )
        text = next((b.text for b in resp.content if b.type == "text"), "").strip()
        # The array may come wrapped in prose or a code fence.
        start, end = text.find("["), text.rfind("]")
        if start != -1 and end != -1:
            questions = json.loads(text[start:end + 1])
            cleaned = [str(q).strip() for q in questions if str(q).strip()]
            if len(cleaned) >= 3:
                return cleaned[:4]
    except Exception:
        pass
    return _FALLBACK
