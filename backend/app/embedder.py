"""Turns text into vectors for meaning search, with Gemini or a local model."""

from __future__ import annotations

from typing import Callable, Protocol

import httpx2
from google import genai
from google.genai import errors, types

from app import config

# About 10,000 tokens. The free tier allows 30,000 a minute, and a request
# larger than that can never succeed, however often it is retried.
_GEMINI_BATCH_SIZE = 25

# Indexing can wait out a rate limit; a reader waiting for an answer cannot.
_INDEXING_RETRIES = types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=10))
_QUESTION_RETRIES = types.HttpOptions(
    timeout=config.ANSWER_TIMEOUT * 1000, retry_options=types.HttpRetryOptions(attempts=2))


# Called with (texts done, texts in total).
OnProgress = Callable[[int, int], None]


class EmbeddingError(Exception):
    """Gemini could not embed the text; the message is safe to show the user."""


class Embedder(Protocol):
    """Questions and passages are embedded separately because Gemini is trained
    to place a question near its answers, which are worded differently."""

    def embed_passages(
        self, texts: list[str], on_progress: OnProgress | None = None
    ) -> list[list[float]]: ...

    def embed_question(self, text: str) -> list[float]: ...


def get_embedder(model: str) -> Embedder:
    """The embedder for a model name. Raises MissingKeyError if it needs a key."""
    return LocalEmbedder() if model == config.LOCAL_EMBED_MODEL else GeminiEmbedder(model)


class GeminiEmbedder:
    def __init__(self, model: str):
        self._model = model
        self._client = genai.Client(api_key=config.require_gemini_key())

    def embed_passages(
        self, texts: list[str], on_progress: OnProgress | None = None
    ) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), _GEMINI_BATCH_SIZE):
            batch = texts[start:start + _GEMINI_BATCH_SIZE]
            vectors.extend(self._embed(batch, "RETRIEVAL_DOCUMENT", _INDEXING_RETRIES))
            if on_progress:
                on_progress(len(vectors), len(texts))
        return vectors

    def embed_question(self, text: str) -> list[float]:
        return self._embed([text], "RETRIEVAL_QUERY", _QUESTION_RETRIES)[0]

    def _embed(self, texts: list[str], task: str, options: types.HttpOptions) -> list[list[float]]:
        try:
            response = self._client.models.embed_content(
                model=self._model,
                contents=texts,
                config=types.EmbedContentConfig(task_type=task, http_options=options),
            )
        except errors.APIError as e:
            if e.code == 429 and "PerDay" in str(e.details):
                raise EmbeddingError(
                    "Gemini's daily limit is used up. It resets at midnight Pacific time.") from e
            if e.code == 429:
                raise EmbeddingError(
                    "Gemini's rate limit was reached. Wait a minute and try again.") from e
            if e.code in (400, 401, 403):
                raise EmbeddingError(
                    "Gemini rejected the request. Check GEMINI_API_KEY in backend/.env.") from e
            raise EmbeddingError(f"Gemini error ({e.code}). Please try again.") from e
        except httpx2.HTTPError as e:  # the SDK raises httpx2 errors, not httpx ones
            raise EmbeddingError("Could not reach Gemini. Please try again.") from e
        return [embedding.values for embedding in response.embeddings]


class LocalEmbedder:
    """Chroma's bundled model: free and offline, but it ignores everything after
    256 word-pieces, which is shorter than most passages."""

    def __init__(self):
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
        self._embed = DefaultEmbeddingFunction()

    def embed_passages(
        self, texts: list[str], on_progress: OnProgress | None = None
    ) -> list[list[float]]:
        return self._embed(texts)  # takes seconds, so progress is not reported

    def embed_question(self, text: str) -> list[float]:
        return self._embed([text])[0]
