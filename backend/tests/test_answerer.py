"""Answerer tests with a stub in place of the Claude API."""

from types import SimpleNamespace

from app import answerer
from app.retriever import RetrievedPassage

# Three pages: "one two" on page 4, "three four" on 5, "five" on 6 (0-based).
PASSAGE = RetrievedPassage(
    parent_id="ch02-p01", chapter_number="2", chapter_title="Branching",
    start_page=4, end_page=6, text="one two three four five", rerank_score=1.0,
    page_breaks=[(0, 4), (8, 5), (19, 6)],
)


def _answer_with_citation(monkeypatch, start: int, end: int):
    sent = {}

    class FakeClient:
        def __init__(self, **_):
            self.messages = SimpleNamespace(create=self.create)

        def create(self, **kwargs):
            sent.update(kwargs)
            citation = SimpleNamespace(
                type="char_location", document_index=0,
                cited_text=PASSAGE.text[start:end],
                start_char_index=start, end_char_index=end,
            )
            return SimpleNamespace(stop_reason="end_turn", content=[
                SimpleNamespace(type="text", text="[ANSWERED] ", citations=None),
                SimpleNamespace(type="text", text="Three and four.", citations=[citation]),
            ])

    monkeypatch.setattr(answerer.anthropic, "Anthropic", FakeClient)
    monkeypatch.setattr(answerer.config, "require_anthropic_key", lambda: "test-key")
    return answerer.generate_answer("What comes after two?", [PASSAGE]), sent


def test_citation_cites_the_page_of_the_quote_not_the_whole_passage(monkeypatch):
    answer, _ = _answer_with_citation(monkeypatch, start=8, end=18)  # "three four"
    assert answer.text == "Three and four."
    assert [(c.start_page, c.end_page) for c in answer.citations] == [(5, 5)]


def test_citation_spanning_a_page_break_keeps_both_pages(monkeypatch):
    answer, _ = _answer_with_citation(monkeypatch, start=4, end=13)  # "two three"
    assert [(c.start_page, c.end_page) for c in answer.citations] == [(4, 5)]


def test_document_title_counts_pages_from_one(monkeypatch):
    _, sent = _answer_with_citation(monkeypatch, start=8, end=18)
    document = sent["messages"][0]["content"][0]
    assert document["title"] == "Chapter 2: Branching, pages 5–7"


def test_document_title_without_a_chapter_number():
    passage = RetrievedPassage(
        parent_id="ch01-p01", chapter_number="", chapter_title="Getting Started",
        start_page=0, end_page=0, text="text", rerank_score=1.0,
    )
    assert answerer._source_title(passage) == "Getting Started, page 1"


def test_refused_question_still_gets_a_reply(monkeypatch):
    refusal = SimpleNamespace(stop_reason="refusal", content=[])
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **_: refusal))
    monkeypatch.setattr(answerer.anthropic, "Anthropic", lambda **_: client)
    monkeypatch.setattr(answerer.config, "require_anthropic_key", lambda: "test-key")

    answer = answerer.generate_answer("A question", [PASSAGE])

    assert answer.text  # speech needs something to read
    assert not answer.out_of_scope and not answer.citations
