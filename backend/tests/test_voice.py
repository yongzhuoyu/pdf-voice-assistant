"""Text-to-speech splitting, with Deepgram stubbed."""

from types import SimpleNamespace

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
