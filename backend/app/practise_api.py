"""HTTP routes for Practise mode."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app import config, library, practise
from app.chunker import ChunkedBook
from app.grading import Status, Verdict
from app.store import display_title

router = APIRouter()


# --- Schemas ---
class ChapterOut(BaseModel):
    index: int
    number: str
    title: str
    passages: int
    practised: int
    due: int


class QuestionRequest(BaseModel):
    doc_id: str
    chapter_index: int | None = None


class QuestionOut(BaseModel):
    question_id: str
    question: str
    chapter_number: str
    chapter_title: str
    is_review: bool


class AnswerRequest(BaseModel):
    question_id: str
    answer: str
    confident: bool


class PointOut(BaseModel):
    text: str
    status: Status
    quote: str
    page: int


class AnswerOut(BaseModel):
    verdict: Verdict
    attempt: int
    final: bool
    feedback: str
    hint: str | None
    confident_error: bool
    points: list[PointOut]  # empty until final
    passage: str | None  # hidden until final


class OverrideRequest(BaseModel):
    question_id: str


class OverrideOut(BaseModel):
    verdict: Verdict
    due: str  # ISO date of the next review


def _load_chunks(request: Request, doc_id: str) -> ChunkedBook:
    if library.get_document(doc_id) is None:
        raise HTTPException(status_code=404, detail="document not found")
    _, chunked, _ = request.app.state.cache.get(doc_id)  # 409 if the book isn't ready
    return chunked


@router.get("/practise/chapters")
def chapters(request: Request, doc_id: str) -> list[ChapterOut]:
    return practise.list_chapters(doc_id, _load_chunks(request, doc_id))


@router.post("/practise/question")
def question(request: Request, req: QuestionRequest) -> QuestionOut:
    asked = practise.ask(req.doc_id, _load_chunks(request, req.doc_id), req.chapter_index)
    return QuestionOut(
        question_id=asked.id, question=asked.question.text,
        chapter_number=asked.child.chapter_number,
        chapter_title=display_title(asked.child.chapter_title), is_review=asked.is_review,
    )


@router.post("/practise/answer")
def answer(req: AnswerRequest) -> AnswerOut:
    text = req.answer.strip()
    if not text:
        raise HTTPException(status_code=400, detail="answer must not be empty")
    if len(text) > config.MAX_ANSWER_CHARS:
        raise HTTPException(status_code=413, detail="that answer is too long.")

    result = practise.submit_answer(req.question_id, text, req.confident)
    asked = result.open_question
    final = asked.final_verdict is not None
    points = [
        PointOut(text=point.text, status=status, quote=point.quote, page=page + 1)
        for point, status, page in zip(asked.question.points, result.grade.statuses, asked.pages)
    ]
    return AnswerOut(
        verdict=result.grade.verdict, attempt=asked.attempts, final=final,
        feedback=result.feedback, hint=None if final else result.grade.hint,
        confident_error=result.confident_error,
        points=points if final else [], passage=asked.child.text if final else None,
    )


@router.post("/practise/override")
def override(req: OverrideRequest) -> OverrideOut:
    spot = practise.override(req.question_id)
    return OverrideOut(verdict=spot.verdict, due=spot.due)
