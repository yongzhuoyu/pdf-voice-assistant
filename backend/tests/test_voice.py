"""Splitting text for speech, with Deepgram stubbed."""

from types import SimpleNamespace

import pytest

from app import voice


def test_long_answers_are_spoken_in_pieces_within_deepgrams_limit(monkeypatch):
    sent = []

    def fake_post(url, *, json, **_):
        sent.append(json["text"])
        return SimpleNamespace(content=b"<%d>" % len(sent))

    monkeypatch.setattr(voice, "_post", fake_post)
    monkeypatch.setattr(voice.config, "require_deepgram_key", lambda: "test-key")
    text = " ".join(f"This is sentence number {i}." for i in range(200))

    audio = voice.synthesize(text)

    assert len(sent) > 1
    assert all(len(piece) <= voice.MAX_TTS_CHARS for piece in sent)
    assert " ".join(sent) == text
    assert audio == b"".join(b"<%d>" % (i + 1) for i in range(len(sent)))


def test_symbols_in_commands_are_said_aloud(monkeypatch):
    sent = []
    monkeypatch.setattr(voice, "_post", lambda url, *, json, **_: (
        sent.append(json["text"]) or SimpleNamespace(content=b"")))
    monkeypatch.setattr(voice.config, "require_deepgram_key", lambda: "test-key")

    voice.synthesize("Run git reset --soft HEAD~. Or revert -m 1, a well-known way - not -5.")

    assert sent == ["Run git reset dash dash soft HEAD tilde . "
                    "Or revert dash m 1, a well-known way - not -5."]


@pytest.mark.parametrize("text, sentences", [
    ("It moves the branch. Then it stops.", ["It moves the branch.", "Then it stops."]),
    ("Use a collection, e.g. Python lists. They can grow.",
     ["Use a collection, e.g. Python lists.", "They can grow."]),
    ("It needs Python 3.12 or later. Pi is 3.14 here.",
     ["It needs Python 3.12 or later.", "Pi is 3.14 here."]),
    ("Run git reset --soft HEAD~. That moves HEAD.",
     ["Run git reset --soft HEAD~.", "That moves HEAD."]),
    ("To stage it all, run git add . Git then tracks it.",
     ["To stage it all, run git add . Git then tracks it."]),
    ("The file is ignored... usually without a word.",
     ["The file is ignored... usually without a word."]),
    ('He said "the tree is clean." Then he left.', ['He said "the tree is clean."', "Then he left."]),
    ("Yes. It moves the branch too.", ["Yes. It moves the branch too."]),
    ("A paragraph without a stop\n\nanother one", ["A paragraph without a stop", "another one"]),
])
def test_sentences_are_split_the_same_way_however_the_text_arrives(text, sentences):
    complete, rest = voice.split_sentences(text)
    assert [*complete, rest] == sentences

    arrived, unfinished = [], ""
    for character in text:
        complete, unfinished = voice.split_sentences(unfinished + character)
        arrived += complete
    assert [*arrived, unfinished] == sentences
