"""API tests that need no API keys: the voice services are replaced by stubs."""

import threading
import time
from types import SimpleNamespace

import anthropic
import httpx
import pytest
from fastapi.testclient import TestClient

from app import api


@pytest.fixture
def client(monkeypatch):
    # Skip the startup work: loading the reranker and touching the real library.
    monkeypatch.setattr(api, "get_reranker", lambda: None)
    monkeypatch.setattr(api.library, "recover_orphaned_jobs", lambda: None)
    with TestClient(api.app) as client:  # one event loop shared by all requests
        yield client


def test_health_answers_while_a_voice_request_is_busy(client, monkeypatch):
    started, release = threading.Event(), threading.Event()

    def slow_transcribe(audio_bytes, content_type):
        started.set()
        release.wait(timeout=5)  # a blocking call, like the real Deepgram request
        return ""

    monkeypatch.setattr(api.voice, "transcribe", slow_transcribe)
    voice_request = threading.Thread(target=lambda: client.post(
        "/voice", files={"audio": ("question.webm", b"audio", "audio/webm")}))
    voice_request.start()
    assert started.wait(timeout=5)

    began = time.monotonic()
    health = client.get("/health")
    waited = time.monotonic() - began
    release.set()
    voice_request.join()

    assert health.status_code == 200
    assert waited < 1, f"/health waited {waited:.1f}s for /voice"


def test_upload_rejects_a_file_that_is_not_a_pdf(client):
    response = client.post("/documents", files={"file": ("book.pdf", b"not a pdf", "application/pdf")})
    assert response.status_code == 400
    assert response.json()["detail"] == "could not read this PDF."


def _ask_with_failing_claude(client, monkeypatch, error):
    def fail(*_):
        raise error

    passages = SimpleNamespace(retrieve=lambda question: [])
    monkeypatch.setattr(api.app.state.cache, "get", lambda doc_id: (passages, None, None))
    monkeypatch.setattr(api, "generate_answer", fail)
    return client.post("/ask", json={"question": "Why?", "doc_id": "book"},
                       headers={"Origin": "http://localhost:5173"})


def test_claude_failure_reaches_the_browser_as_a_readable_error(client, monkeypatch):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    response = _ask_with_failing_claude(
        client, monkeypatch, anthropic.APIConnectionError(request=request))
    assert response.status_code == 502
    assert "Claude" in response.json()["detail"]
    # Without this header the browser hides the response and the UI says
    # "can't reach the server".
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_missing_key_is_reported_as_a_setup_problem(client, monkeypatch):
    response = _ask_with_failing_claude(
        client, monkeypatch, api.config.MissingKeyError("ANTHROPIC_API_KEY is not set."))
    assert response.status_code == 503
    assert response.json()["detail"] == "ANTHROPIC_API_KEY is not set."


def test_uploading_a_book_that_is_already_indexing_does_not_start_again(
        client, monkeypatch, plain_pdf):
    record = api.library.DocumentRecord(
        id="book-1", title="Book", status=api.library.STATUS_INDEXING)
    monkeypatch.setattr(api.library, "find_by_content_hash", lambda _: record)
    monkeypatch.setattr(api.library, "create_document",
                        lambda *a, **k: pytest.fail("started a second indexing job"))
    response = client.post("/documents", files={"file": ("b.pdf", plain_pdf.read_bytes())})
    assert response.json() == {"id": "book-1", "status": "indexing", "duplicate": True}


def test_a_speech_failure_still_returns_the_written_answer(client, monkeypatch):
    def no_speech(text):
        raise api.voice.VoiceError("Could not reach Deepgram.", status_code=503)

    passages = SimpleNamespace(retrieve=lambda question: [])
    monkeypatch.setattr(api.app.state.cache, "get", lambda doc_id: (passages, None, None))
    monkeypatch.setattr(api.voice, "transcribe", lambda *a, **k: "Why?")
    monkeypatch.setattr(api, "generate_answer", lambda *a: api.Answer(text="Because."))
    monkeypatch.setattr(api.voice, "synthesize", no_speech)
    response = client.post("/voice", data={"doc_id": "book"}, files={"audio": ("q.webm", b"audio")})
    body = response.json()
    assert response.status_code == 200
    assert body["answer"] == "Because."
    assert body["audio_base64"] == ""
    assert body["audio_error"] == "Could not reach Deepgram."


def test_an_oversized_recording_is_rejected(client, monkeypatch):
    monkeypatch.setattr(api.config, "MAX_AUDIO_MB", 0)
    response = client.post("/voice", files={"audio": ("q.webm", b"audio")})
    assert response.status_code == 413


def test_a_book_cannot_be_removed_while_it_is_being_indexed(client, monkeypatch):
    record = api.library.DocumentRecord(
        id="book-1", title="Book", status=api.library.STATUS_INDEXING)
    monkeypatch.setattr(api.library, "get_document", lambda _: record)
    monkeypatch.setattr(api.library, "delete_document", lambda _: pytest.fail("deleted"))
    assert client.delete("/documents/book-1").status_code == 409
