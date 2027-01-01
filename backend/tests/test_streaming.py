"""Streamed replies. The real Anthropic SDK runs against a fake Claude server, so
these tests also cover how the SDK reads a stream; Deepgram is a stub."""

import base64
import json
import threading
import time
from types import SimpleNamespace

import anthropic
import httpx
import httpx2
import pytest
import uvicorn
from fastapi.testclient import TestClient

from app import answerer, api, followup, voice
from app.retriever import RetrievedPassage

# "one two" is on page 4, "three four" on 5 (0-based).
PASSAGE = RetrievedPassage(
    parent_id="ch02-p01", chapter_number="2", chapter_title="Branching",
    start_page=4, end_page=5, text="one two three four",
    page_breaks=[(0, 4), (8, 5)],
)
CITATION = {
    "type": "char_location", "document_index": 0, "document_title": "Branching",
    "file_id": None, "cited_text": "three four", "start_char_index": 8, "end_char_index": 18,
}
# Each block is its text in the pieces Claude sends, and its citations. The
# scope tag is cut in two.
BLOCKS = [
    (["[ANSW", "ERED]", "\n\nThe third word is", " three. "], []),
    (["After it comes", " the word four."], [CITATION]),
]
ANSWER = "The third word is three. After it comes the word four."


class FakeClaude(httpx2.SyncByteStream):
    """One streamed reply, as the events Anthropic's API sends."""

    def __init__(self, blocks=BLOCKS, *, stop_reason="end_turn", fail_at_end=False, pause=0.0):
        self.blocks, self.stop_reason = blocks, stop_reason
        self.fail_at_end, self.pause = fail_at_end, pause
        self.pieces_sent = 0
        self.closed = threading.Event()

    def __iter__(self):
        for name, data in self._events():
            yield f"event: {name}\ndata: {json.dumps({'type': name, **data})}\n\n".encode()

    def close(self):
        self.closed.set()

    def _events(self):
        yield "message_start", {"message": {
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
            "content": [], "stop_reason": None, "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1}}}
        yield "content_block_start", {
            "index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}}
        yield "content_block_delta", {
            "index": 0, "delta": {"type": "thinking_delta", "thinking": "Let me look."}}
        yield "content_block_stop", {"index": 0}
        for index, (pieces, citations) in enumerate(self.blocks, start=1):
            yield "content_block_start", {
                "index": index, "content_block": {"type": "text", "text": ""}}
            for citation in citations:
                yield "content_block_delta", {
                    "index": index, "delta": {"type": "citations_delta", "citation": citation}}
            for piece in pieces:
                time.sleep(self.pause)
                self.pieces_sent += 1
                yield "content_block_delta", {
                    "index": index, "delta": {"type": "text_delta", "text": piece}}
            yield "content_block_stop", {"index": index}
        if self.fail_at_end:
            yield "error", {"error": {"type": "overloaded_error", "message": "Overloaded"}}
            return
        yield "message_delta", {
            "delta": {"stop_reason": self.stop_reason, "stop_sequence": None},
            "usage": {"output_tokens": 9}}
        yield "message_stop", {}

    def whole_message(self) -> dict:
        """The same reply without streaming."""
        return {
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
            "stop_reason": self.stop_reason, "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 9},
            "content": [
                {"type": "text", "text": "".join(pieces), "citations": citations or None}
                for pieces, citations in self.blocks],
        }


@pytest.fixture
def use_claude(monkeypatch):
    """Answer every Claude request with the given reply, or HTTP error status."""
    real_client = anthropic.Anthropic

    def use(reply: FakeClaude | int):
        def respond(request: httpx2.Request) -> httpx2.Response:
            if isinstance(reply, int):
                return httpx2.Response(reply, json={"error": {"message": "no"}})
            if json.loads(request.content).get("stream"):
                return httpx2.Response(
                    200, headers={"content-type": "text/event-stream"}, stream=reply)
            return httpx2.Response(200, json=reply.whole_message())

        http_client = httpx2.Client(transport=httpx2.MockTransport(respond))
        monkeypatch.setattr(answerer, "_client", lambda: real_client(
            api_key="test-key", http_client=http_client, max_retries=0))
        return reply

    return use


@pytest.fixture
def searches(monkeypatch):
    """Use PASSAGE as every search result; returns the questions searched for."""
    questions = []

    def retrieve(question):
        questions.append(question)
        return [PASSAGE]

    monkeypatch.setattr(api, "get_reranker", lambda: None)
    monkeypatch.setattr(api.library, "recover_orphaned_jobs", lambda: None)
    monkeypatch.setattr(api.RetrieverCache, "get",
                        lambda self, doc_id: (SimpleNamespace(retrieve=retrieve), None, None))
    return questions


@pytest.fixture
def client(searches, monkeypatch):
    monkeypatch.setattr(voice, "synthesize", lambda text: text.encode())
    with TestClient(api.app) as client:
        yield client


def ask(client, **body) -> list[dict]:
    response = client.post("/ask/stream", json={"question": "Why?", "doc_id": "book", **body})
    assert response.status_code == 200
    return [json.loads(line) for line in response.text.splitlines()]


def text_of(events) -> str:
    return "".join(e["text"] for e in events if e["type"] == "text")


def spoken(events) -> list[str]:
    """The sentences spoken; the stub's audio is just the sentence itself."""
    return [base64.b64decode(e["audio_base64"]).decode() for e in events if e["type"] == "audio"]


# --- The answer's text ---
@pytest.mark.parametrize("pieces", [
    ["[ANSWERED]Yes."],
    ["[ANSWERED]", "\n", "\nYes."],
    list("[ANSWERED] Yes."),
    ["\n[NOT_IN", "_BOOK] ", "Yes."],
    ["Yes."],
    ["Y", "es."],
])
def test_scope_tag_never_appears_however_it_is_cut(pieces):
    assert "".join(answerer._without_tag(pieces)) == "Yes."


def test_text_that_only_looks_like_a_tag_is_kept():
    assert "".join(answerer._without_tag(["[AN", "Y] option"])) == "[ANY] option"


def test_streamed_answer_equals_the_whole_answer(use_claude):
    use_claude(FakeClaude())
    *pieces, streamed = answerer.stream_answer("Why?", [PASSAGE])
    whole = answerer.generate_answer("Why?", [PASSAGE])
    assert streamed == whole
    assert "".join(pieces) == whole.text == ANSWER
    assert [(c.quoted_text, c.start_page) for c in streamed.citations] == [("three four", 5)]


def test_no_passages_needs_no_call_to_claude(use_claude):
    use_claude(500)
    text, answer = answerer.stream_answer("Why?", [])
    assert text == answer.text and answer.out_of_scope


def test_refusal_replaces_what_was_already_written(use_claude):
    use_claude(FakeClaude([(["[ANSWERED] You could"], [])], stop_reason="refusal"))
    *pieces, answer = answerer.stream_answer("Why?", [PASSAGE])
    assert answer == answerer.Answer(text="Sorry, I can't help with that question.")
    assert pieces == ["You could", f"\n\n{answer.text}"]


def test_refusal_with_no_text_is_still_shown(use_claude):
    use_claude(FakeClaude([], stop_reason="refusal"))
    text, answer = answerer.stream_answer("Why?", [PASSAGE])
    assert text == answer.text == "Sorry, I can't help with that question."


# --- The events ---
def test_typed_question_gets_text_then_done(client, use_claude):
    use_claude(FakeClaude())
    *texts, done = ask(client)
    assert {e["type"] for e in texts} == {"text"}
    assert text_of(texts) == ANSWER
    assert done == {
        "type": "done", "answer": ANSWER, "out_of_scope": False,
        "citations": [{"quoted_text": "three four", "chapter_number": "2",
                       "chapter_title": "Branching", "start_page": 6, "end_page": 6}]}


def test_ask_and_its_stream_give_the_same_answer(client, use_claude):
    use_claude(FakeClaude())
    whole = client.post("/ask", json={"question": "Why?", "doc_id": "book"}).json()
    assert whole.pop("searched_for") is None
    assert ask(client)[-1] == {"type": "done", **whole}


def test_spoken_question_gets_transcript_text_audio_and_done(client, use_claude, monkeypatch):
    use_claude(FakeClaude())
    monkeypatch.setattr(voice, "transcribe", lambda *a, **k: "Why?")
    response = client.post("/voice/stream", data={"doc_id": "book"},
                           files={"audio": ("q.webm", b"audio")})
    events = [json.loads(line) for line in response.text.splitlines()]
    assert events[0] == {"type": "transcript", "text": "Why?"}
    assert events[1]["type"] == "text"
    assert events[-1]["type"] == "done"
    assert spoken(events) == ["The third word is three.", "After it comes the word four."]


def test_speech_starts_before_the_answer_is_finished(client, use_claude):
    use_claude(FakeClaude(pause=0.05))
    types = [e["type"] for e in ask(client, speak=True)]
    assert types.index("audio") < len(types) - 1 - types[::-1].index("text")


def test_audio_keeps_its_order_when_a_later_sentence_is_ready_first(
        client, use_claude, monkeypatch):
    second_done = threading.Event()

    def synthesize(text):
        if text.startswith("The third"):
            assert second_done.wait(timeout=5)
        else:
            second_done.set()
        return text.encode()

    use_claude(FakeClaude())
    monkeypatch.setattr(voice, "synthesize", synthesize)
    events = ask(client, speak=True)
    assert [e["index"] for e in events if e["type"] == "audio"] == [0, 1]
    assert spoken(events) == ["The third word is three.", "After it comes the word four."]


def test_speech_failure_is_reported_once_and_keeps_the_text(client, use_claude, monkeypatch):
    def no_speech(text):
        raise voice.VoiceError("Could not reach Deepgram.")

    use_claude(FakeClaude())
    monkeypatch.setattr(voice, "synthesize", no_speech)
    events = ask(client, speak=True)
    assert [e for e in events if e["type"].startswith("audio")] == [
        {"type": "audio_error", "detail": "Could not reach Deepgram."}]
    assert text_of(events) == ANSWER
    assert events[-1]["type"] == "done"


# --- Failures ---
def test_failure_part_way_is_an_error_event(client, use_claude):
    use_claude(FakeClaude(fail_at_end=True))
    events = ask(client)
    assert text_of(events) == ANSWER
    assert events[-1] == {
        "type": "error", "detail": "Claude could not answer just now. Please try again."}


@pytest.mark.parametrize("status, hint", [(401, "API key"), (529, "try again")])
def test_failure_before_the_first_event_is_an_http_error(client, use_claude, status, hint):
    use_claude(status)
    response = client.post("/ask/stream", json={"question": "Why?", "doc_id": "book"})
    assert response.status_code == 502
    assert hint in response.json()["detail"]


def test_bad_requests_keep_their_http_status(client, monkeypatch):
    def unreachable(*a, **k):
        raise voice.VoiceError("Could not reach Deepgram.", status_code=503)

    def post_voice(audio=b"audio", **data):
        return client.post("/voice/stream", data=data, files={"audio": ("q.webm", audio)}).status_code

    assert client.post("/ask/stream", json={"question": " "}).status_code == 400
    assert post_voice(audio=b"", doc_id="book") == 400
    assert post_voice(doc_id="book", history="not json") == 422
    monkeypatch.setattr(voice, "transcribe", lambda *a, **k: "")
    assert post_voice(doc_id="book") == 422
    monkeypatch.setattr(voice, "transcribe", unreachable)
    assert post_voice(doc_id="book") == 503
    monkeypatch.setattr(api.library, "list_documents", lambda: [])
    assert post_voice() == 409


# --- Disconnecting ---
@pytest.fixture
def server_url(searches):
    """A real server: TestClient cannot hang up in the middle of a response."""
    server = uvicorn.Server(uvicorn.Config(api.app, port=0, log_level="error"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join()


def test_hanging_up_stops_claude_and_the_speech(server_url, use_claude, monkeypatch):
    synthesized = []

    def slow_synthesize(text):
        time.sleep(0.2)
        synthesized.append(text)
        return b"audio"

    sentences = [f"This is sentence number {n}. " for n in range(500)]
    claude = use_claude(FakeClaude([(["[ANSWERED] ", *sentences], [])], pause=0.01))
    monkeypatch.setattr(voice, "synthesize", slow_synthesize)
    with httpx.stream("POST", f"{server_url}/ask/stream",
                      json={"question": "Why?", "doc_id": "book", "speak": True}) as response:
        lines = response.iter_lines()
        for _ in range(60):  # long enough for sentences to queue up for speech
            next(lines)

    assert claude.closed.wait(timeout=3)
    assert claude.pieces_sent < 250
    time.sleep(0.5)  # let the sentences already being synthesised finish
    count = len(synthesized)
    time.sleep(0.5)
    assert len(synthesized) == count < 50


# --- Follow-up questions ---
HISTORY = [{"question": "What is a list?", "answer": "A sequence."}]


def test_rewritten_question_is_reported_searched_for_and_answered(
        client, searches, use_claude, monkeypatch):
    asked = []
    real_request = answerer._request

    def record_request(question, passages):
        asked.append(real_request(question, passages))
        return asked[-1]

    use_claude(FakeClaude())
    monkeypatch.setattr(answerer, "_request", record_request)
    monkeypatch.setattr(api, "standalone_question", lambda question, history: "What is a tuple?")

    body = {"question": "And tuples?", "history": HISTORY}
    assert ask(client, **body)[0] == {"type": "searched_for", "text": "What is a tuple?"}
    whole = client.post("/ask", json={"doc_id": "book", **body}).json()
    assert whole["searched_for"] == "What is a tuple?"

    assert searches == ["What is a tuple?"] * 2
    for request in asked:
        *documents, question = request["messages"][0]["content"]
        assert question["text"] == "Question: What is a tuple?"
        assert [d["source"]["data"] for d in documents] == [PASSAGE.text]
        assert "A sequence." not in json.dumps(request)  # history is not a source


def test_voice_history_reaches_the_rewrite(client, use_claude, monkeypatch):
    received = []

    def rewrite(question, history):
        received.extend(history)
        return question

    use_claude(FakeClaude())
    monkeypatch.setattr(voice, "transcribe", lambda *a, **k: "And tuples?")
    monkeypatch.setattr(api, "standalone_question", rewrite)
    client.post("/voice/stream", files={"audio": ("q.webm", b"audio")},
                data={"doc_id": "book", "history": json.dumps(HISTORY)})
    assert received == [followup.Turn(**HISTORY[0])]
