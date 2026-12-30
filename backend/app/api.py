"""
FastAPI app — exposes the retrieval pipeline over HTTP, with voice in/out and
multi-document (upload-your-own-book) support.

Design notes:
- Retrievers are expensive to load (cross-encoder + Chroma collection), so we
  cache one per document and reuse it across requests, loading lazily on first
  use. Think of it like a connection pool, keyed by document.
- Every route is a plain `def`: each makes blocking calls (Deepgram, Claude,
  PDF parsing), and FastAPI runs `def` routes in a thread pool, so one slow
  request does not hold up the others.
- Uploading a book kicks off indexing in a BACKGROUND thread (one LLM call per
  chunk; quick for a short book, longer for a large one). The upload request
  returns immediately with a document id; the UI polls /documents/{id} for
  progress.

Endpoints:
  GET  /health                 — liveness
  GET  /documents              — list all books + their indexing status
  POST /documents              — upload a PDF, start background indexing
  GET  /documents/{id}         — one book's status/progress
  GET  /document?doc_id=...    — metadata (title, chapters, pages) for a book
  POST /ask     {question, doc_id?}      — grounded answer + citations (text)
  POST /voice   (audio, doc_id?)         — spoken question -> spoken answer
"""

from __future__ import annotations

import base64
import hashlib
import io
import logging
import threading
from contextlib import asynccontextmanager

import anthropic
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from pypdf import PdfReader

from app import config, library, voice
from app.embedder import EmbeddingError
from app.retriever import Retriever, get_reranker
from app.store import display_title
from app.answerer import generate_answer, Answer


# --- Retriever cache (one per document, lazy-loaded) ---
class RetrieverCache:
    def __init__(self):
        self._by_doc: dict[str, tuple] = {}   # doc_id -> (Retriever, chunked, info)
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
        retriever = Retriever(index, chunked)
        info = library.document_info_for(doc_id, chunked, rec.title, rec.n_pages)
        return retriever, chunked, info

    def evict(self, doc_id: str):
        with self._lock:
            self._by_doc.pop(doc_id, None)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Fail any indexing jobs orphaned by a previous restart.
    library.recover_orphaned_jobs()
    # Warm the cross-encoder reranker at startup so the first query (or the
    # /document call right after an upload) doesn't block while weights load —
    # that stall looked like the app hanging after an upload.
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


@app.exception_handler(anthropic.APIError)
def claude_error(request: Request, exc: anthropic.APIError):
    _log.error("Claude request failed", exc_info=exc)
    if isinstance(exc, anthropic.AuthenticationError):
        detail = "Claude rejected the API key. Check ANTHROPIC_API_KEY in backend/.env."
    else:
        detail = "Claude could not answer just now. Please try again."
    return JSONResponse(status_code=502, content={"detail": detail})


@app.exception_handler(EmbeddingError)
def embedding_error(request: Request, exc: EmbeddingError):
    _log.error("Gemini request failed", exc_info=exc)
    return JSONResponse(status_code=502, content={"detail": str(exc)})


@app.exception_handler(config.MissingKeyError)
def missing_key_error(request: Request, exc: config.MissingKeyError):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


# --- Schemas ---
class AskRequest(BaseModel):
    question: str
    doc_id: str | None = None


class CitationOut(BaseModel):
    quoted_text: str
    chapter_number: str
    chapter_title: str
    start_page: int
    end_page: int


class AskResponse(BaseModel):
    answer: str
    out_of_scope: bool
    citations: list[CitationOut]


class VoiceResponse(AskResponse):
    transcript: str
    audio_base64: str         # empty if speech failed; see audio_error
    audio_error: str = ""
    audio_mime: str = "audio/mpeg"


def _to_response(answer: Answer) -> AskResponse:
    # Pages are 0-based internally; present them 1-based to the user (page 0 -> 1).
    return AskResponse(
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


def _default_doc_id() -> str | None:
    """The most recent ready document, or None if the library is empty."""
    for rec in library.list_documents():
        if rec.status == library.STATUS_READY:
            return rec.id
    return None


def _resolve_doc_id(doc_id: str | None) -> str:
    """
    Use the given doc, or fall back to the most recent ready document. Raises if
    none is available — used by /ask and /voice, where you can't answer without
    a book.
    """
    resolved = doc_id or _default_doc_id()
    if resolved is None:
        raise HTTPException(status_code=409, detail="no document is ready yet")
    return resolved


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
def upload_document(file: UploadFile = File(...), title: str | None = Form(None)):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="please upload a .pdf file")
    pdf_bytes = file.file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="empty file")

    # Size guard.
    max_bytes = config.MAX_UPLOAD_MB * 1024 * 1024
    if len(pdf_bytes) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"PDF is too large (max {config.MAX_UPLOAD_MB} MB).",
        )

    # Page-count guard + that it's a readable PDF at all.
    try:
        n_pages = len(PdfReader(io.BytesIO(pdf_bytes)).pages)
    except Exception:
        raise HTTPException(status_code=400, detail="could not read this PDF.")
    if n_pages > config.MAX_UPLOAD_PAGES:
        raise HTTPException(
            status_code=413,
            detail=f"PDF has too many pages ({n_pages}; max {config.MAX_UPLOAD_PAGES}).",
        )

    # Duplicate guard: if this exact PDF is ready or already being indexed,
    # return that document instead of paying to index it twice.
    existing = library.find_by_content_hash(hashlib.sha256(pdf_bytes).hexdigest())
    if existing:
        return {"id": existing.id, "status": existing.status, "duplicate": True}

    doc_id = library.create_document(pdf_bytes, file.filename, title=title)
    # Index in the background so the request returns immediately.
    threading.Thread(target=library.build_document, args=(doc_id,), daemon=True).start()
    return {"id": doc_id, "status": library.STATUS_INDEXING}


@app.delete("/documents/{doc_id}")
def delete_document(doc_id: str):
    rec = library.get_document(doc_id)
    if rec and rec.status == library.STATUS_INDEXING:
        raise HTTPException(status_code=409, detail="this book is still being prepared.")
    if not library.delete_document(doc_id):
        raise HTTPException(status_code=404, detail="document not found (or cannot be removed)")
    app.state.cache.evict(doc_id)
    return {"deleted": doc_id}


@app.get("/document")
def document(doc_id: str | None = None):
    # An empty library is a valid state, not an error — return a clean null
    # document rather than a 409, so the frontend's first load is quiet.
    resolved = doc_id or _default_doc_id()
    if resolved is None:
        return {"id": None}
    _, _, info = app.state.cache.get(resolved)
    rec = library.get_document(resolved)
    questions = rec.questions if rec else []
    return {"id": resolved, "questions": questions, **info}


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest):
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="question must not be empty")
    doc_id = _resolve_doc_id(req.doc_id)
    retriever, _, _ = app.state.cache.get(doc_id)
    passages = retriever.retrieve(question)
    answer = generate_answer(question, passages)
    return _to_response(answer)


@app.post("/voice", response_model=VoiceResponse)
def voice_ask(audio: UploadFile = File(...), doc_id: str | None = Form(None)):
    audio_bytes = audio.file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="empty audio upload")
    if len(audio_bytes) > config.MAX_AUDIO_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail="that recording is too long.")

    content_type = audio.content_type or "audio/webm"
    try:
        transcript = voice.transcribe(audio_bytes, content_type=content_type)
    except voice.VoiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    if not transcript:
        raise HTTPException(status_code=422,
                            detail="could not transcribe audio; please try again")

    doc_id = _resolve_doc_id(doc_id)
    retriever, _, _ = app.state.cache.get(doc_id)
    passages = retriever.retrieve(transcript)
    answer = generate_answer(transcript, passages)

    # The written answer is worth showing even if it can't be read aloud.
    audio_out, audio_error = b"", ""
    try:
        audio_out = voice.synthesize(answer.text)
    except voice.VoiceError as e:
        audio_error = e.message

    base = _to_response(answer)
    return VoiceResponse(
        **base.model_dump(),
        transcript=transcript,
        audio_base64=base64.b64encode(audio_out).decode("ascii"),
        audio_error=audio_error,
    )
