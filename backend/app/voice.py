"""Speech to text and text to speech, through Deepgram's REST API (ADR 0006)."""

from __future__ import annotations

import base64
import re
import textwrap
from collections import deque
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Protocol

import httpx

from app import config

_DG_LISTEN = "https://api.deepgram.com/v1/listen"
_DG_SPEAK = "https://api.deepgram.com/v1/speak"

AUDIO_MIME = "audio/mpeg"

# Deepgram rejects longer text with a 413.
MAX_TTS_CHARS = 2000

_TIMEOUT = httpx.Timeout(30.0)

# A full stop only ends a sentence if it follows a word (not the "." in
# "git add .") and the next word does not start in lower case. A new line
# always ends one.
_SENTENCE_END = re.compile(r"""(?<=\S)[.!?]["')\]”’]*\s+(?=[^\sa-z])|\s*\n\s*(?=\S)""")
_ABBREVIATION = re.compile(r"\b(e\.g|i\.e|cf|vs|figs?|pp?|dr|mrs?|ms|prof)\.$", re.IGNORECASE)

# Deepgram skips these, so "git reset --soft HEAD~" would lose its meaning.
_SPOKEN_SYMBOLS = [
    (re.compile(r"(?<!\S)--(?=\w)"), "dash dash "),
    (re.compile(r"(?<!\S)-(?=[a-zA-Z])"), "dash "),
    (re.compile(r"(?<=\w)~"), " tilde "),
]

# Shorter sentences ("Yes.") sound clipped on their own, so they join the next.
_MIN_SENTENCE_CHARS = 20


class VoiceError(Exception):
    """A speech failure with a message safe to show the user and an HTTP status."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _post(url: str, *, params, headers, **kw) -> httpx.Response:
    """POST to Deepgram, turning any failure into a VoiceError."""
    try:
        resp = httpx.post(url, params=params, headers=headers, timeout=_TIMEOUT, **kw)
        resp.raise_for_status()
        return resp
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        if code in (401, 403):
            raise VoiceError(
                "Deepgram rejected the request. Check DEEPGRAM_API_KEY in backend/.env.") from e
        raise VoiceError(f"Deepgram error ({code}).") from e
    except httpx.RequestError as e:
        raise VoiceError(f"Could not reach Deepgram: {e}", status_code=503) from e


def transcribe(audio_bytes: bytes, *, content_type: str = "audio/webm") -> str:
    """Speech to text; empty if no speech was heard. Raises VoiceError."""
    key = config.require_deepgram_key()
    params = {
        "model": config.ASR_MODEL,
        "smart_format": "true",
        "punctuate": "true",
    }
    headers = {"Authorization": f"Token {key}", "Content-Type": content_type}
    resp = _post(_DG_LISTEN, params=params, headers=headers, content=audio_bytes)
    data = resp.json()
    try:
        return data["results"]["channels"][0]["alternatives"][0]["transcript"].strip()
    except (KeyError, IndexError):
        return ""


class Synthesizer(Protocol):
    """Any function that turns text into audio, so the voice provider can change."""

    def __call__(self, text: str) -> bytes: ...


def synthesize(text: str) -> bytes:
    """Text to speech, as MP3. Raises VoiceError."""
    key = config.require_deepgram_key()
    for symbol, words in _SPOKEN_SYMBOLS:
        text = symbol.sub(words, text)
    params = {"model": config.TTS_MODEL, "encoding": "mp3"}
    headers = {"Authorization": f"Token {key}", "Content-Type": "application/json"}
    # MP3 is a stream of independent frames, so the pieces can simply be joined.
    return b"".join(
        _post(_DG_SPEAK, params=params, headers=headers, json={"text": piece}).content
        for piece in _speakable_pieces(text)
    )


class Speaker:
    """Speaks an answer while it is still being written.

    Sentences are synthesised side by side, but their audio events always come
    out in order. After one failure it stays silent, because an answer with a
    sentence missing could mean something else.
    """

    def __init__(self, synthesizer: Synthesizer):
        self._synthesize = synthesizer
        self._pool = ThreadPoolExecutor(max_workers=config.TTS_CONCURRENCY)
        self._clips: deque[Future[bytes]] = deque()
        self._unfinished = ""
        self._clips_sent = 0
        self._failed = False

    def add(self, text: str) -> None:
        """Take more of the answer and start on any sentence it completes."""
        sentences, self._unfinished = split_sentences(self._unfinished + text)
        for sentence in sentences:
            self._start(sentence)

    def ready_events(self) -> Iterator[dict]:
        """The next clips in order, stopping at the first one not finished yet."""
        while self._clips and self._clips[0].done():
            yield self._next_event()

    def remaining_events(self) -> Iterator[dict]:
        """Speak the end of the answer and wait for every clip still to come."""
        self._start(self._unfinished.strip())
        self._unfinished = ""
        while self._clips:
            yield self._next_event()

    def close(self) -> None:
        """Drop the sentences not started yet, without waiting for the others."""
        self._clips.clear()
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _start(self, sentence: str) -> None:
        if sentence and not self._failed:
            self._clips.append(self._pool.submit(self._synthesize, sentence))

    def _next_event(self) -> dict:
        try:
            audio = self._clips.popleft().result()
        except (VoiceError, config.MissingKeyError) as e:
            self._failed = True
            self.close()
            return {"type": "audio_error", "detail": str(e)}
        event = {"type": "audio", "index": self._clips_sent, "mime": AUDIO_MIME,
                 "audio_base64": base64.b64encode(audio).decode("ascii")}
        self._clips_sent += 1
        return event


def split_sentences(text: str) -> tuple[list[str], str]:
    """The complete sentences in text, and the unfinished rest.

    A sentence counts as complete once the next one has begun, because only
    then is it clear that a full stop was not part of "e.g." or "3.12".
    """
    sentences: list[str] = []
    start = 0
    for match in _SENTENCE_END.finditer(text):
        sentence = text[start:match.end()].strip()
        if len(sentence) >= _MIN_SENTENCE_CHARS and not _ABBREVIATION.search(sentence):
            sentences.append(sentence)
            start = match.end()
    return sentences, text[start:]


def _speakable_pieces(text: str) -> list[str]:
    """Split text at sentence ends into pieces of at most MAX_TTS_CHARS."""
    pieces: list[str] = []
    complete, rest = split_sentences(text)
    for sentence in [*complete, rest]:
        for part in textwrap.wrap(sentence, MAX_TTS_CHARS):  # splits only an over-long sentence
            if pieces and len(pieces[-1]) + 1 + len(part) <= MAX_TTS_CHARS:
                pieces[-1] += " " + part
            else:
                pieces.append(part)
    return pieces
