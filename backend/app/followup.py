"""Makes a follow-up question searchable on its own (ADR 0013): after a question
about lists, "What about tuples?" becomes "How do tuples work in Python?"."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import anthropic

from app import config

_log = logging.getLogger(__name__)

_SYSTEM = (
    "You prepare questions for searching a book. You get the recent conversation "
    "and the reader's new question.\n"
    "\n"
    "If the new question only makes sense with the conversation (it says \"it\", "
    "\"that\" or \"what about...\"), rewrite it as one question that makes sense on "
    "its own. Take only the missing names and topics from the conversation; add "
    "nothing else.\n"
    "If it already makes sense on its own, or starts a new topic, repeat it "
    "exactly.\n"
    "\n"
    "Never answer the question. Output only the question."
)


@dataclass
class Turn:
    """One earlier question and the answer it got."""

    question: str
    answer: str


def standalone_question(question: str, history: list[Turn]) -> str:
    """The question, rewritten only if it depends on the history.

    A rewrite that fails or takes too long returns the question unchanged.
    """
    if not history:
        return question
    client = anthropic.Anthropic(
        api_key=config.require_anthropic_key(), timeout=config.REWRITE_TIMEOUT, max_retries=0)
    try:
        resp = client.messages.create(
            model=config.CONTEXT_MODEL,
            max_tokens=200,
            system=_SYSTEM,
            messages=[{"role": "user", "content": _prompt(question, history)}],
        )
    except anthropic.APIError as e:
        _log.warning("Could not rewrite a follow-up question: %s", e)
        return question

    rewritten = next((b.text for b in resp.content if b.type == "text"), "").strip()
    # Anything but "end_turn" is a refusal or a question cut short.
    if resp.stop_reason != "end_turn" or not rewritten or _same_words(rewritten, question):
        return question
    return rewritten


def _prompt(question: str, history: list[Turn]) -> str:
    limit = config.HISTORY_CHARS
    turns = "\n\n".join(
        f"Reader: {turn.question[:limit]}\nAnswer: {turn.answer[:limit]}"
        for turn in history[-config.HISTORY_TURNS:]
    )
    return (f"<conversation>\n{turns}\n</conversation>\n\n"
            f"<new_question>\n{question}\n</new_question>")


def _same_words(a: str, b: str) -> bool:
    """Whether two questions differ only in capitals and punctuation."""
    return re.findall(r"\w+", a.lower()) == re.findall(r"\w+", b.lower())
