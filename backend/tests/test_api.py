"""API tests that need no API keys: the voice services are replaced by stubs."""

import threading
import time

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
