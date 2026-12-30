"""Chapter detection: outline first, then large-font headings, then page blocks."""

import pytest
from pypdf import PdfWriter

from app.parser import _split_label, _without_running_lines, parse_pdf


# --- headings path (test_pdf has no outline) ---

def test_headings_used_when_there_is_no_outline(book):
    assert book.structure == "headings"


def test_detects_exactly_four_chapters(book):
    assert [c.number for c in book.chapters] == ["I", "II", "III", "IV"]


def test_page_ranges_are_contiguous_and_cover_book(book):
    for a, b in zip(book.chapters, book.chapters[1:]):
        assert b.start_page == a.end_page + 1
    assert book.chapters[0].start_page == 0
    assert book.chapters[-1].end_page == book.n_pages - 1


def test_scene_break_not_detected_as_chapter(book):
    # Chapter I contains a body-font "II."; only large-font headings count.
    assert book.chapters[0].end_page > book.chapters[0].start_page
    assert book.chapters[1].title == "A SECOND CHAPTER"


def test_wrapped_title_reassembled(book):
    title = book.chapters[2].title
    assert title.startswith("A CHAPTER WHOSE HEADING")
    assert title.endswith("ONTO A SECOND LINE")


def test_title_with_apostrophe(book):
    assert book.chapters[3].title == "THE READER'S LAST CHAPTER"


def test_chapter_text_belongs_to_its_chapter(book):
    for ch in book.chapters:
        assert f"Chapter {ch.index} sentence 1 " in ch.text
        others = {i for i in range(1, 5) if i != ch.index}
        assert not any(f"Chapter {i} sentence" in ch.text for i in others)


# --- outline path ---

def test_outline_wins_over_headings(outlined_book):
    assert outlined_book.structure == "outline"


def test_outline_chapters_and_labels(outlined_book):
    got = [(c.number, c.title) for c in outlined_book.chapters]
    assert got == [("", "Front matter"), ("", "Getting Started"), ("2", "Branching")]


def test_navigation_entries_dropped_but_still_end_the_previous_chapter(outlined_book):
    # "Contents" starts on page 4, so "Getting Started" ends on page 3; the
    # "Index" page (9) belongs to no chapter.
    front, started, branching = outlined_book.chapters
    assert (front.start_page, front.end_page) == (0, 0)
    assert (started.start_page, started.end_page) == (1, 3)
    assert (branching.start_page, branching.end_page) == (6, 8)


def test_chapter_indexes_are_consecutive(outlined_book):
    assert [c.index for c in outlined_book.chapters] == [1, 2, 3]


# --- page-block path ---

def test_page_blocks_when_no_outline_or_headings(plain_book):
    assert plain_book.structure == "pages"
    got = [(c.title, c.start_page, c.end_page) for c in plain_book.chapters]
    assert got == [("Pages 1–20", 0, 19), ("Pages 21–40", 20, 39), ("Pages 41–45", 40, 44)]


# --- labels ---

def test_split_label():
    assert _split_label("VII. THE BLUE CARBUNCLE") == ("VII", "THE BLUE CARBUNCLE")
    assert _split_label("Chapter 1 Statements") == ("1", "Statements")
    assert _split_label("CHAPTER IV The End") == ("IV", "The End")
    assert _split_label("3. Loops") == ("3", "Loops")


def test_split_label_leaves_plain_titles_alone():
    for title in ["Getting Started", "A Tour of Git", "I Am Here", "Chapter Summary",
                  "Appendix A: Git in Other Environments"]:
        assert _split_label(title) == ("", title)


def test_single_root_entry_is_the_book_not_a_chapter(tmp_path, plain_pdf):
    """Some tools nest every chapter under one entry for the book itself."""
    path = tmp_path / "nested.pdf"
    writer = PdfWriter(clone_from=str(plain_pdf))
    root = writer.add_outline_item(title="My Lecture Notes", page_number=0)
    writer.add_outline_item(title="Sorting", page_number=0, parent=root)
    writer.add_outline_item(title="Hashing", page_number=10, parent=root)
    writer.write(str(path))
    assert [c.title for c in parse_pdf(path).chapters] == ["Sorting", "Hashing"]


def test_pdf_without_text_is_rejected_with_a_reason(tmp_path):
    path = tmp_path / "scan.pdf"
    writer = PdfWriter()
    writer.add_blank_page(300, 300)
    writer.write(str(path))
    with pytest.raises(ValueError, match="no readable text"):
        parse_pdf(path)


# --- running headers and footers ---

def test_running_headers_and_page_numbers_are_removed():
    pages = []
    for i in range(20):
        printed = i - 3  # the printed numbers start after three unnumbered pages
        body = f"Body of page {i}.\nThe loop ran {i} times and printed\n46"
        footer = f"{printed}     3 • Objects" if i % 2 else f"3.{i} • A section title     {printed}"
        pages.append(f"{body}\n{footer}\nFree at example.org" if printed > 0 else body)
    cleaned = _without_running_lines(pages)
    assert cleaned == [f"Body of page {i}.\nThe loop ran {i} times and printed\n46" for i in range(20)]


def test_pages_without_running_lines_are_unchanged():
    pages = [f"Page {i} has text.\nTRY IT" if i % 8 == 0 else f"Page {i} has text." for i in range(1, 33)]
    assert _without_running_lines(pages) == pages
