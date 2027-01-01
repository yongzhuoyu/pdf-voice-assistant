"""Starter questions, with a stub in place of the Claude API."""

from types import SimpleNamespace

import pytest

from app import suggestions


@pytest.mark.parametrize("reply, expected", [
    ('Here you go: ["Why?", "How?", "When?"]', ["Why?", "How?", "When?"]),
    ("Sorry, I have no ideas.", suggestions._FALLBACK),
    ('["Only one?"]', suggestions._FALLBACK),
])
def test_an_unusable_reply_gives_general_questions(monkeypatch, chunked, reply, expected):
    message = SimpleNamespace(content=[SimpleNamespace(type="text", text=reply)])
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **_: message))
    monkeypatch.setattr(suggestions.anthropic, "Anthropic", lambda **_: client)
    monkeypatch.setattr(suggestions.config, "ANTHROPIC_API_KEY", "test-key")
    assert suggestions.generate_starter_questions("Book", chunked) == expected
