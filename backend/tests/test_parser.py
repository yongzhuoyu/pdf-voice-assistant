"""
Parser tests — chapter detection is the foundation of the whole retrieval
pipeline, so these check it against the synthetic book built in conftest.py,
where we know the right answer: 4 chapters, a scene break that must be ignored,
a wrapped heading and an apostrophe. Plus unit tests for the heading helper.
"""

from app.parser import _split_number_title


def test_detects_exactly_four_chapters(book):
    assert len(book.chapters) == 4


def test_chapter_numbers_in_order(book):
    assert [c.number for c in book.chapters] == ["I", "II", "III", "IV"]


def test_page_ranges_are_contiguous_and_cover_book(book):
    # Ranges are contiguous and the last chapter reaches the final page.
    for a, b in zip(book.chapters, book.chapters[1:]):
        assert b.start_page == a.end_page + 1
    assert book.chapters[-1].end_page == book.n_pages - 1


def test_scene_break_not_detected_as_chapter(book):
    # Chapter I contains a body-font "II." scene break. Font-size detection
    # must ignore it, so chapter I still spans several pages.
    first = book.chapters[0]
    assert first.end_page > first.start_page
    assert book.chapters[1].title == "A SECOND CHAPTER"


def test_wrapped_title_reassembled(book):
    # Chapter III's heading wraps onto two lines; the full title must survive.
    title = book.chapters[2].title
    assert title.startswith("A CHAPTER WHOSE HEADING")
    assert title.endswith("ONTO A SECOND LINE")


def test_title_with_apostrophe(book):
    assert book.chapters[3].title == "THE READER'S LAST CHAPTER"


def test_chapter_text_belongs_to_its_chapter(book):
    # Every sentence names its chapter, so each chapter's text should mention
    # only its own number.
    for ch in book.chapters:
        assert f"Chapter {ch.index} sentence 1 " in ch.text
        others = {i for i in range(1, 5) if i != ch.index}
        assert not any(f"Chapter {i} sentence" in ch.text for i in others)


# --- helper unit tests ---

def test_split_number_title_basic():
    assert _split_number_title("VII. THE ADVENTURE OF THE BLUE CARBUNCLE") == \
        ("VII", "THE ADVENTURE OF THE BLUE CARBUNCLE")


def test_split_number_title_rejects_non_heading():
    # A line that doesn't start with a roman numeral + dot isn't a heading.
    assert _split_number_title("I had called upon my friend") is None
