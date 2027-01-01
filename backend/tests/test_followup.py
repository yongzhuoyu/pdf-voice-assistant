"""Rewriting follow-up questions, with a stub in place of the Claude API."""

from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from app import config, followup
from app.followup import Turn, standalone_question

HISTORY = [Turn("What is a list?", "A list is a changeable sequence.")]


@pytest.fixture
def haiku(monkeypatch):
    """Set `reply` or `error`; `prompts` holds what was sent."""
    stub = SimpleNamespace(reply="", stop_reason="end_turn", error=None, prompts=[])

    def create(**kwargs):
        stub.prompts.append(kwargs["messages"][0]["content"])
        if stub.error:
            raise stub.error
        return SimpleNamespace(stop_reason=stub.stop_reason,
                               content=[SimpleNamespace(type="text", text=stub.reply)])

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    monkeypatch.setattr(followup.anthropic, "Anthropic", lambda **_: client)
    monkeypatch.setattr(config, "require_anthropic_key", lambda: "test-key")
    return stub


def test_follow_up_is_rewritten(haiku):
    haiku.reply = " What is a tuple in Python?\n"
    assert standalone_question("What about tuples?", HISTORY) == "What is a tuple in Python?"
    assert "A list is a changeable sequence." in haiku.prompts[0]


def test_first_question_makes_no_call(haiku):
    assert standalone_question("What is a list?", []) == "What is a list?"
    assert not haiku.prompts


def test_rewrite_that_changes_only_punctuation_is_ignored(haiku):
    haiku.reply = '"What is a list?"'
    assert standalone_question("what is a list", HISTORY) == "what is a list"


@pytest.mark.parametrize("problem", [
    {"error": anthropic.APITimeoutError(request=httpx2.Request("POST", "https://test"))},
    {"reply": "  "},
    {"reply": "What is a tuple and how", "stop_reason": "max_tokens"},
    {"reply": "I can't", "stop_reason": "refusal"},
])
def test_failed_rewrite_falls_back_to_the_question(haiku, problem):
    vars(haiku).update(problem)
    assert standalone_question("What about tuples?", HISTORY) == "What about tuples?"


def test_only_recent_history_is_sent_and_long_answers_are_cut(haiku):
    haiku.reply = "A question?"
    history = [Turn(f"Question {n}?", "x" * 10_000) for n in range(5)]
    standalone_question("What about tuples?", history)
    prompt = haiku.prompts[0]
    assert [n for n in range(5) if f"Question {n}?" in prompt] == [2, 3, 4]
    assert prompt.count("x") == config.HISTORY_TURNS * config.HISTORY_CHARS
