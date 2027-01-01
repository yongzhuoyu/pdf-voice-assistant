"""Practise mode over HTTP: the real flow, schedule and files, with Claude stubbed."""

import json
import threading
from dataclasses import replace
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import api, library, practise, weak_spots
from app.grading import Contradiction, DraftPoint, Grade, PractiseError, Question, check_quotes

DOC = "book-1"
WRONG = Grade(["covered", "contradicted"], [Contradiction(
    claim="It is big.", passage_says="It is small.")], hint="Think about size.")
PARTIAL = Grade(["covered", "missing"], [], hint="There is one more.")
RIGHT = Grade(["covered", "covered"], [], hint="")


@pytest.fixture
def client(monkeypatch, tmp_path, chunked):
    monkeypatch.setattr(library, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(library, "REGISTRY_PATH", tmp_path / "registry.json")
    (tmp_path / DOC).mkdir()
    library._save_registry({
        DOC: library.DocumentRecord(id=DOC, title="Book", status=library.STATUS_READY),
        "new": library.DocumentRecord(id="new", title="New", status=library.STATUS_INDEXING)})
    monkeypatch.setattr(library, "load_document", lambda doc_id: (chunked, None))
    monkeypatch.setattr(api, "Retriever", lambda index, chunked: None)
    monkeypatch.setattr(api, "get_reranker", lambda: None)
    monkeypatch.setattr(api.library, "recover_orphaned_jobs", lambda: None)
    monkeypatch.setattr(practise, "_open", {})
    set_today(monkeypatch, "2027-01-04")
    with TestClient(api.app) as client:
        yield client


@pytest.fixture(autouse=True)
def asked(monkeypatch):
    """Write questions without Claude; returns (child id, earlier questions) per call."""
    calls = []

    def write_question(child, earlier):
        calls.append((child.id, list(earlier)))
        words = child.text.split()  # 17 words is one whole, unique sentence
        return Question(text=f"Question {len(calls)}?", points=check_quotes([
            DraftPoint(text="The first point.", quote=" ".join(words[:17])),
            DraftPoint(text="The last point.", quote=" ".join(words[-17:])),
        ], child.text))

    monkeypatch.setattr(practise, "write_question", write_question)
    return calls


def set_today(monkeypatch, day: str):
    monkeypatch.setattr(weak_spots, "today", lambda: date.fromisoformat(day))


def grades(monkeypatch, *results: Grade):
    queue = list(results)
    monkeypatch.setattr(practise, "grade_answer", lambda *_: queue.pop(0))


def ask(client, chapter_index=None) -> dict:
    response = client.post("/practise/question",
                           json={"doc_id": DOC, "chapter_index": chapter_index})
    assert response.status_code == 200, response.text
    return response.json()


def answer(client, question_id, confident=False, text="An answer"):
    return client.post("/practise/answer", json={
        "question_id": question_id, "answer": text, "confident": confident})


def only_spot() -> weak_spots.Spot:
    [spot] = weak_spots.load(DOC).values()
    return spot


# --- One question ---

def test_a_wrong_answer_gets_a_hint_then_the_passage_is_revealed(client, monkeypatch, asked):
    grades(monkeypatch, WRONG, PARTIAL)
    question = ask(client)
    assert question.keys() == {
        "question_id", "question", "chapter_number", "chapter_title", "is_review"}

    first = answer(client, question["question_id"]).json()
    assert first == {
        "verdict": "incorrect", "attempt": 1, "final": False, "feedback": "Not quite.",
        "hint": "Think about size.", "confident_error": False, "points": [], "passage": None}
    assert weak_spots.load(DOC) == {}

    second = answer(client, question["question_id"]).json()
    assert (second["verdict"], second["attempt"], second["final"]) == ("partial", 2, True)
    assert second["hint"] is None
    assert [p["status"] for p in second["points"]] == ["covered", "missing"]
    assert all(p["quote"] in second["passage"] for p in second["points"])
    assert "The last point." in second["feedback"]
    assert weak_spots.load(DOC).keys() == {asked[0][0]}

    assert answer(client, question["question_id"]).status_code == 409


def test_a_correct_first_answer_is_final(client, monkeypatch):
    grades(monkeypatch, RIGHT)
    result = answer(client, ask(client)["question_id"]).json()
    assert result["final"] and result["attempt"] == 1 and result["passage"]


def test_each_quote_has_its_own_page_counted_from_one(client, monkeypatch, book, chunked):
    # A passage that runs over a page break, so the two quotes are on different pages.
    chapter = book.chapters[0]
    page_of = {page: " ".join(text.split()) for page, text in chapter.page_texts}
    child = next(c for c in chunked.children if c.chapter_index == chapter.index
                 and " ".join(c.text.split()[-17:]) in page_of.get(c.page + 1, ""))
    monkeypatch.setattr(practise, "_next_passages", lambda *_: [child])
    grades(monkeypatch, RIGHT)
    points = answer(client, ask(client)["question_id"]).json()["points"]
    assert [p["page"] for p in points] == [child.page + 1, child.page + 2]


def test_being_sure_of_a_wrong_answer_is_flagged(client, monkeypatch):
    grades(monkeypatch, WRONG, RIGHT)
    question_id = ask(client)["question_id"]
    first = answer(client, question_id, confident=True).json()
    assert first["confident_error"] and "sure" in first["feedback"]
    assert "small" not in first["feedback"]  # the book's version stays hidden for the retry

    assert not answer(client, question_id, confident=True).json()["confident_error"]
    assert only_spot().confident_error  # still remembered from the first attempt


def test_a_failed_grading_call_does_not_use_up_the_retry(client, monkeypatch):
    def cut_short(*_):
        raise PractiseError("Claude's reply was cut short.", 502)

    question_id = ask(client)["question_id"]
    monkeypatch.setattr(practise, "grade_answer", cut_short)
    response = answer(client, question_id)
    assert (response.status_code, response.json()["detail"]) == (
        502, "Claude's reply was cut short.")
    grades(monkeypatch, WRONG)
    assert answer(client, question_id).json()["attempt"] == 1


def test_a_double_click_is_rejected_while_the_first_answer_is_graded(client, monkeypatch):
    started, release = threading.Event(), threading.Event()

    def slow_grade(*_):
        started.set()
        release.wait(timeout=5)
        return WRONG

    monkeypatch.setattr(practise, "grade_answer", slow_grade)
    question_id = ask(client)["question_id"]
    first = threading.Thread(target=answer, args=(client, question_id))
    first.start()
    assert started.wait(timeout=5)
    second = answer(client, question_id)
    release.set()
    first.join()
    assert second.status_code == 409
    assert practise._open[question_id].attempts == 1


# --- Schedule ---

@pytest.mark.parametrize("box, verdict, first_try, expected", [
    (1, "correct", True, 2), (5, "correct", True, 5), (3, "correct", False, 3),
    (4, "partial", False, 1), (4, "incorrect", False, 1)])
def test_boxes(box, verdict, first_try, expected):
    assert weak_spots.next_box(box, verdict, first_try) == expected


def test_gaps_grow_while_answers_are_right_and_restart_when_wrong(client, monkeypatch, asked):
    chapter = practise._askable(api.app.state.cache.get(DOC)[1])[-1]
    monkeypatch.setattr(practise, "_askable", lambda chunked: [chapter])  # one passage only
    seen = []
    for results in ([RIGHT], [RIGHT], [WRONG, WRONG], [WRONG, RIGHT]):
        grades(monkeypatch, *results)
        question = ask(client)
        for _ in results:
            answer(client, question["question_id"])
        spot = only_spot()
        seen.append((question["is_review"], spot.box, spot.due))
        set_today(monkeypatch, spot.due)
    assert seen == [(False, 2, "2027-01-07"), (True, 3, "2027-01-14"),
                    (True, 1, "2027-01-15"), (True, 1, "2027-01-16")]
    # Every re-test was given the questions already asked, so it could ask a new one.
    assert asked[3] == (chapter.id, ["Question 1?", "Question 2?", "Question 3?"])


def _spot(due, box=1, confident_error=False):
    return weak_spots.Spot(box=box, due=due, verdict="partial", confident=False,
                           confident_error=confident_error)


def test_due_passages_come_first_then_unseen_ones(client, chunked):
    ids = [c.id for c in practise._askable(chunked)]
    spots = {ids[0]: _spot("2027-01-04", box=2), ids[1]: _spot("2027-01-04"),
             ids[2]: _spot("2027-01-04", box=2, confident_error=True),
             ids[3]: _spot("2027-01-02", box=3), ids[4]: _spot("2027-01-05")}
    order = [c.id for c in practise._next_passages(chunked, None, spots)]
    assert order[:4] == [ids[3], ids[2], ids[1], ids[0]]
    assert sorted(order[4:]) == sorted(ids[5:])  # ids[4] is not due until tomorrow


def test_a_finished_chapter_says_when_the_next_review_is(client, monkeypatch, chunked):
    chapter = chunked.children[-1].chapter_index
    passages = [c for c in practise._askable(chunked) if c.chapter_index == chapter]
    monkeypatch.setattr(weak_spots, "load", lambda _: {c.id: _spot("2027-01-06") for c in passages})
    response = client.post("/practise/question", json={"doc_id": DOC, "chapter_index": chapter})
    assert response.status_code == 409
    assert "6 January" in response.json()["detail"]


def test_an_unusable_passage_is_skipped(client, monkeypatch, asked):
    write, failures = practise.write_question, iter([True, False])

    def sometimes(child, earlier):
        if next(failures):
            raise PractiseError("nothing to ask", 502)
        return write(child, earlier)

    monkeypatch.setattr(practise, "write_question", sometimes)
    assert ask(client)["question"] == "Question 1?"


def test_front_matter_answer_keys_and_short_passages_are_not_asked_about(chunked):
    good = practise._askable(chunked)[0]
    book = type(chunked)(parents=[], children=[
        good, replace(good, text="Too short."),
        *(replace(good, chapter_title=t) for t in
          ("Front matter", "Preface by the Author", "Answer Key", "CONTRIBUTORS", "References")),
        replace(good, chapter_title="References and Pointers")])
    assert [c.chapter_title for c in practise._askable(book)] == [
        good.chapter_title, "References and Pointers"]


# --- Override, chapters and removal ---

def test_disputing_a_verdict_counts_the_answer_as_right(client, monkeypatch):
    grades(monkeypatch, WRONG, WRONG)
    question_id = ask(client)["question_id"]
    dispute = {"question_id": question_id}
    assert client.post("/practise/override", json=dispute).status_code == 409  # not answered yet
    answer(client, question_id, confident=True)
    assert client.post("/practise/override", json=dispute).status_code == 409  # not final yet
    answer(client, question_id, confident=True)
    assert only_spot().box == 1

    assert client.post("/practise/override", json=dispute).json() == {
        "verdict": "correct", "due": "2027-01-07"}
    spot = only_spot()
    assert (spot.box, spot.verdict, spot.overridden, spot.confident_error) == (
        2, "correct", True, False)
    assert client.post("/practise/override", json=dispute).status_code == 409  # only once


def test_chapters_count_practised_and_due_passages(client, monkeypatch, chunked):
    grades(monkeypatch, WRONG, WRONG)
    chapter = chunked.children[-1].chapter_index
    question_id = ask(client, chapter)["question_id"]
    answer(client, question_id)
    answer(client, question_id)

    def counts():
        listed = client.get("/practise/chapters", params={"doc_id": DOC}).json()
        row = next(c for c in listed if c["index"] == chapter)
        assert row.keys() == {"index", "number", "title", "passages", "practised", "due"}
        return row["practised"], row["due"]

    assert counts() == (1, 0)
    set_today(monkeypatch, "2027-01-05")
    assert counts() == (1, 1)


def test_removing_a_book_removes_its_practice_history(client, monkeypatch, tmp_path):
    class Chroma:
        def delete_collection(self, name): pass

    monkeypatch.setattr(library, "chroma_client", Chroma)
    grades(monkeypatch, RIGHT, RIGHT)
    answer(client, ask(client)["question_id"])
    still_open = ask(client)["question_id"]
    assert json.loads((tmp_path / DOC / "practise.json").read_text())

    assert client.delete(f"/documents/{DOC}").status_code == 200
    assert not (tmp_path / DOC).exists()
    assert answer(client, still_open).status_code == 404

    # Removed while an answer was being graded: saving must not bring the folder back.
    weak_spots.save_result(DOC, "ch01-p01-c01", box=1, verdict="partial", confident=False,
                           confident_error=False, question="Why?")
    assert not (tmp_path / DOC).exists()


# --- Request errors ---

def test_bad_requests_have_clear_errors(client, monkeypatch):
    assert client.get("/practise/chapters", params={"doc_id": "nope"}).status_code == 404
    assert client.get("/practise/chapters", params={"doc_id": "new"}).status_code == 409
    for doc_id, chapter, status in (("nope", None, 404), ("new", None, 409), (DOC, 99, 404)):
        response = client.post("/practise/question",
                               json={"doc_id": doc_id, "chapter_index": chapter})
        assert response.status_code == status and response.json()["detail"]
    assert answer(client, "nope").status_code == 404
    assert client.post("/practise/override", json={"question_id": "nope"}).status_code == 404
    question_id = ask(client)["question_id"]
    assert answer(client, question_id, text="  ").status_code == 400
    assert answer(client, question_id, text="a" * 5001).status_code == 413


def test_transcribe_and_speak(client, monkeypatch):
    monkeypatch.setattr(api.voice, "transcribe", lambda audio, content_type: "Hello.")
    monkeypatch.setattr(api.voice, "synthesize", lambda text: b"mp3 of " + text.encode())
    clip = {"audio": ("a.webm", b"audio", "audio/webm")}
    assert client.post("/transcribe", files=clip).json() == {"transcript": "Hello."}
    spoken = client.post("/speak", json={"text": "Hi"})
    assert (spoken.content, spoken.headers["content-type"]) == (b"mp3 of Hi", "audio/mpeg")
    assert client.post("/speak", json={"text": " "}).status_code == 400
    assert client.post("/transcribe", files={"audio": ("a.webm", b"")}).status_code == 400

    def unreachable(*_, **__):
        raise api.voice.VoiceError("Could not reach Deepgram.", status_code=503)

    monkeypatch.setattr(api.voice, "transcribe", lambda *_, **__: "")
    assert client.post("/transcribe", files=clip).status_code == 422
    monkeypatch.setattr(api.voice, "transcribe", unreachable)
    response = client.post("/transcribe", files=clip)
    assert (response.status_code, response.json()["detail"]) == (503, "Could not reach Deepgram.")
