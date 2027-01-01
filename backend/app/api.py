"""The HTTP API: the library of books, and questions about them by text or voice.

Routes are plain `def` because they make blocking calls: FastAPI runs each one
in a thread pool, so a slow question does not hold up other requests.

Practise mode is in practise_api.py; /transcribe and /speak are in speech_api.py.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import threading
from collections.abc import Iterator
from contextlib import asynccontextmanager, closing
from typing import Annotated

import anthropic
from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Json
from pypdf import PdfReader
from starlette.background import BackgroundTask

from app import config, library, practise_api, speech_api, voice
from app.answerer import Answer, stream_answer
from app.embedder import EmbeddingError
from app.followup import Turn, standalone_question
from app.grading import PractiseError
from app.retriever import Retriever, get_reranker
from app.speech_api import transcribe_upload
from app.store import display_title


class RetrieverCache:
    """Keeps each book's search index in memory after its first question."""

    def __init__(self):
        self._by_doc: dict[str, tuple] = {}   # doc_id -> (Retriever, chunks)
        self._lock = threading.Lock()

    def get(self, doc_id: str):
        with self._lock:  # held while loading, so a book is loaded only once
            if doc_id not in self._by_doc:
                self._by_doc[doc_id] = self._load(doc_id)
            return self._by_doc[doc_id]

    def _load(self, doc_id: str) -> tuple:
        rec = library.get_document(doc_id)
        if not rec or rec.status != library.STATUS_READY:
            raise HTTPException(status_code=409, detail="document is not ready")
        chunked, index = library.load_document(doc_id)
        return Retriever(index, chunked), chunked

    def evict(self, doc_id: str):
        with self._lock:
            self._by_doc.pop(doc_id, None)


@asynccontextmanager
async def lifespan(app: FastAPI):
    library.recover_orphaned_jobs()
    # Load the model now, or the first question would seem to hang.
    get_reranker()
    app.state.cache = RetrieverCache()
    yield


app = FastAPI(title="PDF Voice Assistant", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Errors ---
# Left unhandled, these become bare 500s without CORS headers, which the browser
# hides from the UI; it would then say the server is unreachable.
_log = logging.getLogger(__name__)


def _error_detail(exc: Exception) -> str:
    """What to tell the user about a failure."""
    if isinstance(exc, anthropic.AuthenticationError):
        return "Claude rejected the API key. Check ANTHROPIC_API_KEY in backend/.env."
    if isinstance(exc, anthropic.APIError):
        return "Claude could not answer just now. Please try again."
    if isinstance(exc, (EmbeddingError, config.MissingKeyError)):
        return str(exc)
    return "Something went wrong. Please try again."


@app.exception_handler(anthropic.APIError)
def claude_error(request: Request, exc: anthropic.APIError):
    _log.error("Claude request failed", exc_info=exc)
    return JSONResponse(status_code=502, content={"detail": _error_detail(exc)})


@app.exception_handler(EmbeddingError)
def embedding_error(request: Request, exc: EmbeddingError):
    _log.error("Gemini request failed", exc_info=exc)
    return JSONResponse(status_code=502, content={"detail": _error_detail(exc)})


@app.exception_handler(config.MissingKeyError)
def missing_key_error(request: Request, exc: config.MissingKeyError):
    return JSONResponse(status_code=503, content={"detail": _error_detail(exc)})


@app.exception_handler(PractiseError)
@app.exception_handler(voice.VoiceError)
def readable_error(request: Request, exc: PractiseError | voice.VoiceError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


app.include_router(practise_api.router)
app.include_router(speech_api.router)


# --- Schemas ---
class AskRequest(BaseModel):
    question: str
    doc_id: str
    history: list[Turn] = []  # oldest first


class CitationOut(BaseModel):
    """A citation as the user sees it, with pages counted from 1."""

    quoted_text: str
    chapter_number: str
    chapter_title: str
    start_page: int
    end_page: int


class AnswerOut(BaseModel):
    answer: str
    out_of_scope: bool
    citations: list[CitationOut]


def _to_response(answer: Answer) -> AnswerOut:
    return AnswerOut(
        answer=answer.text,
        out_of_scope=answer.out_of_scope,
        citations=[
            CitationOut(
                quoted_text=c.quoted_text, chapter_number=c.chapter_number,
                chapter_title=display_title(c.chapter_title), start_page=c.start_page + 1,
                end_page=c.end_page + 1,
            )
            for c in answer.citations
        ],
    )


def _retriever_for(doc_id: str) -> Retriever:
    retriever, _ = app.state.cache.get(doc_id)
    return retriever


# --- Streamed replies (ADR 0012) ---
def _reply_events(
    question: str, history: list[Turn], retriever: Retriever, *, speak: bool
) -> Iterator[dict]:
    """Search for the question, then yield the answer as it is written and spoken."""
    search_question = standalone_question(question, history)
    if search_question != question:
        yield {"type": "searched_for", "text": search_question}
    passages = retriever.retrieve(search_question)

    # Leaving this block, for whatever reason, stops both Claude and the speech.
    with (closing(stream_answer(search_question, passages)) as parts,
          closing(voice.Speaker(voice.synthesize)) as speaker):
        for part in parts:
            if isinstance(part, Answer):
                answer = part
                continue
            yield {"type": "text", "text": part}
            if speak:
                speaker.add(part)
                yield from speaker.ready_events()
        if speak:
            yield from speaker.remaining_events()

    yield {"type": "done", **_to_response(answer).model_dump()}


def _stream(events: Iterator[dict]) -> StreamingResponse:
    """Send events as JSON Lines.

    The status code goes out before the first event, so the first one is
    produced here: if that fails, the client still gets a normal HTTP error.
    """
    first = next(events)

    def lines() -> Iterator[str]:
        yield json.dumps(first) + "\n"
        try:
            for event in events:
                yield json.dumps(event) + "\n"
        except Exception as exc:
            _log.error("A streamed reply failed part-way", exc_info=exc)
            yield json.dumps({"type": "error", "detail": _error_detail(exc)}) + "\n"

    # Starlette stops reading `lines` when the client disconnects, then runs the
    # background task, which ends the work still going on behind `events`.
    return StreamingResponse(
        lines(), media_type="application/jsonl", background=BackgroundTask(events.close))


# --- Endpoints ---
@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/documents")
def documents():
    return [vars(r) for r in library.list_documents()]


@app.get("/documents/{doc_id}")
def document_status(doc_id: str):
    rec = library.get_document(doc_id)
    if not rec:
        raise HTTPException(status_code=404, detail="document not found")
    return vars(rec)


@app.post("/documents")
def upload_document(file: UploadFile):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="please upload a .pdf file")
    pdf_bytes = file.file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="empty file")

    max_bytes = config.MAX_UPLOAD_MB * 1024 * 1024
    if len(pdf_bytes) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"PDF is too large (max {config.MAX_UPLOAD_MB} MB).",
        )

    try:
        n_pages = len(PdfReader(io.BytesIO(pdf_bytes)).pages)
    except Exception:  # pypdf raises many kinds of error for a damaged file
        raise HTTPException(status_code=400, detail="could not read this PDF.") from None
    if n_pages > config.MAX_UPLOAD_PAGES:
        raise HTTPException(
            status_code=413,
            detail=f"PDF has too many pages ({n_pages}; max {config.MAX_UPLOAD_PAGES}).",
        )

    # Indexing the same PDF twice would cost money for nothing.
    existing = library.find_by_content_hash(hashlib.sha256(pdf_bytes).hexdigest())
    if existing:
        return {"id": existing.id, "status": existing.status}

    doc_id = library.create_document(pdf_bytes, file.filename)
    # Indexing takes minutes; the client polls /documents/{id} for progress.
    threading.Thread(target=library.build_document, args=(doc_id,), daemon=True).start()
    return {"id": doc_id, "status": library.STATUS_INDEXING}


@app.delete("/documents/{doc_id}")
def delete_document(doc_id: str):
    rec = library.get_document(doc_id)
    if rec and rec.status == library.STATUS_INDEXING:
        raise HTTPException(status_code=409, detail="this book is still being prepared.")
    if not library.delete_document(doc_id):
        raise HTTPException(status_code=404, detail="document not found")
    app.state.cache.evict(doc_id)
    return {"deleted": doc_id}


@app.post("/documents/{doc_id}/open", status_code=204)
def open_document(doc_id: str) -> None:
    """Load a book's search index now, so its first question is quick."""
    app.state.cache.get(doc_id)


@app.post("/ask/stream")
def ask_stream(req: AskRequest) -> StreamingResponse:
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="question must not be empty")
    return _stream(_reply_events(question, req.history, _retriever_for(req.doc_id), speak=False))


@app.post("/voice/stream")
def voice_stream(
    audio: UploadFile,
    doc_id: Annotated[str, Form()],
    history: Annotated[Json[list[Turn]], Form()] = [],  # oldest first, as JSON text
) -> StreamingResponse:
    retriever = _retriever_for(doc_id)  # first, so a missing book costs no transcription
    transcript = transcribe_upload(audio)

    def events() -> Iterator[dict]:
        yield {"type": "transcript", "text": transcript}
        yield from _reply_events(transcript, history, retriever, speak=True)

    return _stream(events())
