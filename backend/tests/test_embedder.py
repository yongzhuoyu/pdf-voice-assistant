"""Embedding tests with stubs in place of Gemini."""

from types import SimpleNamespace

import pytest
from google import genai
from google.genai import errors, types

from app import config, embedder, indexer, library
from app.chunker import ChildChunk, ChunkedBook


@pytest.fixture
def gemini_calls(monkeypatch):
    """Replace the Gemini client; each text's vector is [its number]."""
    calls = []

    def embed_content(*, model, contents, config):
        calls.append((config.task_type, len(contents)))
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[float(t)]) for t in contents])

    client = SimpleNamespace(models=SimpleNamespace(embed_content=embed_content))
    monkeypatch.setattr(embedder.config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(embedder.genai, "Client", lambda **_: client)
    return calls


def test_passages_are_sent_in_batches_and_keep_their_order(gemini_calls):
    progress = []
    vectors = embedder.GeminiEmbedder("model").embed_passages(
        [str(i) for i in range(60)], lambda done, total: progress.append((done, total)))
    assert vectors == [[float(i)] for i in range(60)]
    assert gemini_calls == [("RETRIEVAL_DOCUMENT", n) for n in (25, 25, 10)]
    assert progress == [(25, 60), (50, 60), (60, 60)]


def test_a_full_batch_fits_the_free_tiers_tokens_per_minute():
    largest_passage = config.CHILD_CHUNK_TOKENS * 1.5 + 60  # plus its context sentence
    assert embedder._GEMINI_BATCH_SIZE * largest_passage < 30_000


def test_questions_use_the_question_task(gemini_calls):
    assert embedder.GeminiEmbedder("model").embed_question("7") == [7.0]
    assert gemini_calls == [("RETRIEVAL_QUERY", 1)]


def test_rejected_key_gives_a_readable_error(monkeypatch):
    def reject(**_):
        raise errors.ClientError(400, {"error": {"message": "API key not valid"}})

    client = SimpleNamespace(models=SimpleNamespace(embed_content=reject))
    monkeypatch.setattr(embedder.config, "GEMINI_API_KEY", "wrong-key")
    monkeypatch.setattr(embedder.genai, "Client", lambda **_: client)
    with pytest.raises(embedder.EmbeddingError, match="GEMINI_API_KEY"):
        embedder.GeminiEmbedder("model").embed_question("Why?")


def test_the_daily_limit_is_named_so_nobody_waits_a_minute_for_it(monkeypatch):
    def used_up(**_):
        raise errors.ClientError(429, {"error": {"details": [
            {"violations": [{"quotaId": "EmbedContentRequestsPerDayPerProject-FreeTier"}]}]}})

    client = SimpleNamespace(models=SimpleNamespace(embed_content=used_up))
    monkeypatch.setattr(embedder.config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(embedder.genai, "Client", lambda **_: client)
    with pytest.raises(embedder.EmbeddingError, match="daily limit"):
        embedder.GeminiEmbedder("model").embed_question("Why?")


def test_unreachable_gemini_gives_a_readable_error(monkeypatch):
    # The real SDK against a closed local port, to check which error it raises.
    options = types.HttpOptions(base_url="http://127.0.0.1:9")
    client = genai.Client(api_key="test-key", http_options=options)
    monkeypatch.setattr(embedder.config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(embedder.genai, "Client", lambda **_: client)
    with pytest.raises(embedder.EmbeddingError, match="Could not reach Gemini"):
        embedder.GeminiEmbedder("model").embed_question("Why?")


def test_an_index_is_searched_with_the_model_that_built_it(monkeypatch, tmp_path):
    class FakeEmbedder:
        def __init__(self, model):
            self.size = {"small": 2, "large": 3}[model]  # sizes differ, as real models' do

        def embed_passages(self, texts, on_progress=None):
            return [[1.0] * self.size for _ in texts]

        def embed_question(self, text):
            return [1.0] * self.size

    monkeypatch.setattr(indexer, "get_embedder", FakeEmbedder)
    monkeypatch.setattr(indexer.config, "CHROMA_DIR", tmp_path)
    child = ChildChunk(id="c1", parent_id="p1", chapter_index=1, chapter_number="1",
                       chapter_title="T", page=0, text="loops")
    chunked = ChunkedBook(parents=[], children=[child])

    monkeypatch.setattr(indexer.config, "EMBED_MODEL", "small")
    indexer.build_index(chunked, document_id="book")
    monkeypatch.setattr(indexer.config, "EMBED_MODEL", "large")
    assert indexer.index_model("book") == "small"
    index = indexer.load_index(chunked, document_id="book")
    assert [cid for cid, _ in index.dense_search("loops", k=1)] == ["c1"]


def test_missing_key_fails_indexing_before_any_claude_call(monkeypatch, tmp_path, plain_pdf):
    monkeypatch.setattr(library, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(library, "REGISTRY_PATH", tmp_path / "registry.json")
    monkeypatch.setattr(library.config, "GEMINI_API_KEY", None)
    monkeypatch.setattr(library, "contextualize",
                        lambda *a, **k: pytest.fail("paid for Claude calls first"))
    doc_id = library.create_document(plain_pdf.read_bytes(), "book.pdf")
    library.build_document(doc_id)
    record = library.get_document(doc_id)
    assert record.status == library.STATUS_FAILED
    assert "GEMINI_API_KEY is not set" in record.error
