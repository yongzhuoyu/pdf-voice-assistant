"""Which page a quote is cited on. test_streaming.py covers the rest."""

from types import SimpleNamespace

from app import answerer
from app.chunker import ParentChunk

# Three pages: "one two" on page 4, "three four" on 5, "five" on 6 (0-based).
PASSAGE = ParentChunk(
    id="ch02-p01", chapter_index=2, chapter_number="2", chapter_title="Branching",
    start_page=4, end_page=6, text="one two three four five",
    page_breaks=[(0, 4), (8, 5), (19, 6)],
)


def _cited_pages(start: int, end: int) -> list[tuple[int, int]]:
    """The pages given for a quote of PASSAGE.text[start:end]."""
    citation = SimpleNamespace(document_index=0, cited_text=PASSAGE.text[start:end],
                               start_char_index=start, end_char_index=end)
    message = SimpleNamespace(stop_reason="end_turn", content=[
        SimpleNamespace(type="text", text="[ANSWERED] An answer.", citations=[citation])])
    return [(c.start_page, c.end_page) for c in answerer._to_answer(message, [PASSAGE]).citations]


def test_citation_cites_the_page_of_the_quote_not_the_whole_passage():
    assert _cited_pages(start=8, end=18) == [(5, 5)]  # "three four"


def test_citation_spanning_a_page_break_keeps_both_pages():
    assert _cited_pages(start=4, end=13) == [(4, 5)]  # "two three"


def test_document_title_counts_pages_from_one():
    assert answerer._source_title(PASSAGE) == "Chapter 2: Branching, pages 5–7"


def test_document_title_without_a_chapter_number():
    passage = ParentChunk(
        id="ch01-p01", chapter_index=1, chapter_number="", chapter_title="Getting Started",
        start_page=0, end_page=0, text="text", page_breaks=[(0, 0)],
    )
    assert answerer._source_title(passage) == "Getting Started, page 1"
