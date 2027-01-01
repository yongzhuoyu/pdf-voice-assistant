"""Practise mode: choose a passage, ask about it, give one hint and a retry, then
reveal the passage and schedule the next review (ADRs 0007 and 0011)."""

from __future__ import annotations

import random
import re
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date

from app import config, library, weak_spots
from app.answerer import page_at
from app.chunker import ChildChunk, ChunkedBook
from app.grading import Grade, PractiseError, Question, Verdict, grade_answer, write_question
from app.store import display_title

# Chapters with nothing to learn from, or that would give the answers away.
_SKIPPED_TITLES = re.compile(
    r"^(front matter|licen[sc]e|foreword|dedications?|contributors|acknowledge?ments"
    r"|about the authors?|copyright|bibliography|references|glossary|solutions"
    r"|(preface|answer key|answers)\b.*)$", re.IGNORECASE)

# Passages to try before giving up, as some hold only exercises or output.
_PASSAGES_TO_TRY = 3
# Questions nobody answered would otherwise pile up in memory.
_MAX_OPEN_QUESTIONS = 100


@dataclass
class OpenQuestion:
    """A question that has been asked, kept here so the browser never holds the answer."""

    id: str
    doc_id: str
    child: ChildChunk
    question: Question
    pages: list[int]  # 0-based page of each key point's quote
    box: int  # the passage's box before this question
    is_review: bool
    attempts: int = 0
    confident: bool = False
    confident_error: bool = False
    final_verdict: Verdict | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)


@dataclass
class Result:
    """What the learner is told after an attempt."""

    open_question: OpenQuestion
    grade: Grade
    confident_error: bool
    feedback: str


_open: dict[str, OpenQuestion] = {}
_open_lock = threading.Lock()


def list_chapters(doc_id: str, chunked: ChunkedBook) -> list[dict]:
    """Each chapter that can be practised, with how much is done and due."""
    spots = weak_spots.load(doc_id)
    today = weak_spots.today().isoformat()
    chapters: dict[int, dict] = {}
    for child in _askable(chunked):
        chapter = chapters.setdefault(child.chapter_index, {
            "index": child.chapter_index, "number": child.chapter_number,
            "title": display_title(child.chapter_title),
            "passages": 0, "practised": 0, "due": 0,
        })
        spot = spots.get(child.id)
        chapter["passages"] += 1
        chapter["practised"] += spot is not None
        chapter["due"] += spot is not None and spot.due <= today
    return list(chapters.values())


def ask(doc_id: str, chunked: ChunkedBook, chapter_index: int | None) -> OpenQuestion:
    """Ask about a passage of one chapter, or of the whole book if None."""
    spots = weak_spots.load(doc_id)
    error = None
    for child in _next_passages(chunked, chapter_index, spots)[:_PASSAGES_TO_TRY]:
        spot = spots.get(child.id)
        try:
            question = write_question(child, spot.questions if spot else [])
        except PractiseError as e:
            error = e
            continue
        open_question = OpenQuestion(
            id=uuid.uuid4().hex, doc_id=doc_id, child=child, question=question,
            pages=_quote_pages(question, child, chunked),
            box=spot.box if spot else 1, is_review=spot is not None,
        )
        with _open_lock:
            _open[open_question.id] = open_question
            if len(_open) > _MAX_OPEN_QUESTIONS:
                del _open[next(iter(_open))]  # the oldest
        return open_question
    raise error


def submit_answer(question_id: str, answer: str, confident: bool) -> Result:
    """Grade an attempt. It is final if correct, or if it was the second."""
    open_question = _find(question_id)
    with _one_at_a_time(open_question):
        if open_question.final_verdict:
            raise PractiseError("This question has already been answered.", 409)
        grade = grade_answer(open_question.question, open_question.child.text, answer)

        # Counted only now, so a failed request doesn't use up the retry.
        open_question.attempts += 1
        confident_error = confident and grade.verdict == "incorrect"
        open_question.confident = confident
        open_question.confident_error |= confident_error
        if grade.verdict == "correct" or open_question.attempts == 2:
            open_question.final_verdict = grade.verdict
            _record(open_question, weak_spots.next_box(
                open_question.box, grade.verdict, first_try=open_question.attempts == 1))
        return Result(open_question, grade, confident_error,
                      _feedback(open_question, grade, confident_error))


def override(question_id: str) -> weak_spots.Spot:
    """Accept the learner's word that a wrong or partial final verdict was unfair."""
    open_question = _find(question_id)
    with _one_at_a_time(open_question):
        if open_question.final_verdict is None:
            raise PractiseError("Answer the question before disputing the verdict.", 409)
        if open_question.final_verdict == "correct":
            raise PractiseError("This answer is already marked correct.", 409)
        open_question.final_verdict = "correct"
        open_question.confident_error = False
        # Treated as right first time: the hint came from a verdict they dispute.
        return _record(open_question, weak_spots.next_box(
            open_question.box, "correct", first_try=True), overridden=True)


# --- internals ---

def _askable(chunked: ChunkedBook) -> list[ChildChunk]:
    return [c for c in chunked.children
            if not _SKIPPED_TITLES.match(c.chapter_title.strip())
            and len(c.text.split()) >= config.MIN_PRACTISE_WORDS]


def _next_passages(chunked: ChunkedBook, chapter_index: int | None,
                   spots: dict[str, weak_spots.Spot]) -> list[ChildChunk]:
    """Passages to ask about, best first: those due for review, then unseen ones."""
    passages = [c for c in _askable(chunked)
                if chapter_index is None or c.chapter_index == chapter_index]
    if not passages:
        raise PractiseError("There is nothing to practise in this part of the book.", 404)

    today = weak_spots.today().isoformat()
    seen = [c for c in passages if c.id in spots]
    seen.sort(key=lambda c: weak_spots.due_order(spots[c.id]))
    due = [c for c in seen if spots[c.id].due <= today]
    unseen = [c for c in passages if c.id not in spots]
    random.shuffle(unseen)
    if not due and not unseen:
        next_day = date.fromisoformat(spots[seen[0].id].due)
        raise PractiseError("You have practised everything here. The next review is due on "
                            f"{next_day.day} {next_day:%B}.", 409)
    return due + unseen


def _quote_pages(question: Question, child: ChildChunk, chunked: ChunkedBook) -> list[int]:
    parent = next(p for p in chunked.parents if p.id == child.parent_id)
    if not parent.page_breaks:
        return [child.page] * len(question.points)
    child_start = parent.text.find(child.text)
    return [page_at(parent.page_breaks, child_start + p.start) for p in question.points]


def _find(question_id: str) -> OpenQuestion:
    open_question = _open.get(question_id)
    if open_question is None or library.get_document(open_question.doc_id) is None:
        raise PractiseError("This question is no longer open. Please ask for a new one.", 404)
    return open_question


@contextmanager
def _one_at_a_time(open_question: OpenQuestion):
    """Reject a double click, which would otherwise use up the retry."""
    if not open_question.lock.acquire(blocking=False):
        raise PractiseError("This question is already being checked.", 409)
    try:
        yield
    finally:
        open_question.lock.release()


def _record(open_question: OpenQuestion, box: int, overridden: bool = False) -> weak_spots.Spot:
    return weak_spots.save_result(
        open_question.doc_id, open_question.child.id, box=box,
        verdict=open_question.final_verdict, confident=open_question.confident,
        confident_error=open_question.confident_error,
        question=open_question.question.text, overridden=overridden)


def _feedback(open_question: OpenQuestion, grade: Grade, confident_error: bool) -> str:
    """Feedback to read aloud, built from the grade so it can't disagree with the verdict."""
    if grade.verdict == "correct":
        return "That's right."
    covered = grade.statuses.count("covered")
    if grade.verdict == "partial":
        parts = [f"Partly right: you have {covered} of the {len(grade.statuses)} main points."]
    elif confident_error:
        parts = ["You were sure, but this isn't right, so it is worth a close look."]
    else:
        parts = ["Not quite."]
    if open_question.final_verdict:  # before then, this would give the answer away
        parts += [f"You said: {c.claim} The book says: {c.passage_says}"
                  for c in grade.contradictions]
        missed = [p.text for p, status in zip(open_question.question.points, grade.statuses)
                  if status != "covered"]
        if missed:
            parts.append("What to remember: " + " ".join(missed))
    return " ".join(parts)
