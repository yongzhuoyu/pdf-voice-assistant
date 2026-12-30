"""Generated test PDFs, so every test knows the right answer.

- test_pdf: 4 chapters with large-font headings "I."-"IV.", a body-font "II."
  scene break, a heading that wraps onto two lines, and an apostrophe. Every
  sentence names its chapter and number.
- outlined_book: the same PDF plus an outline, including navigation entries.
- plain_book: 45 pages of body text with no outline or headings.
"""

import sys
from pathlib import Path

import pytest
from pypdf import PdfWriter
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

# Make `app` importable when pytest runs from backend/.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.chunker import chunk_book  # noqa: E402
from app.parser import parse_pdf  # noqa: E402

HEADING = ParagraphStyle("H", fontName="Helvetica-Bold", fontSize=20, leading=24, spaceAfter=18)
BODY = ParagraphStyle("B", fontName="Helvetica", fontSize=11, leading=15)

# (heading, number of body sentences). Chapter I is long enough to span pages.
CHAPTERS = [
    ("I. THE FIRST CHAPTER", 140),
    ("II. A SECOND CHAPTER", 40),
    ("III. A CHAPTER WHOSE HEADING IS LONG ENOUGH TO WRAP ONTO A SECOND LINE", 40),
    ("IV. THE READER'S LAST CHAPTER", 40),
]


def sentence(chapter: int, n: int) -> str:
    """A unique, traceable sentence, e.g. 'Chapter 2 sentence 7 describes ...'."""
    return (f"Chapter {chapter} sentence {n} describes a small fact about "
            f"the topic of this chapter in plain words.")


def build_test_pdf(path: Path) -> None:
    story = []
    for ci, (heading, n_sentences) in enumerate(CHAPTERS, start=1):
        if ci > 1:
            story.append(PageBreak())
        story.append(Paragraph(heading, HEADING))
        # Paragraphs of 10 sentences each.
        for start in range(1, n_sentences + 1, 10):
            text = " ".join(sentence(ci, n) for n in range(start, min(start + 10, n_sentences + 1)))
            story.append(Paragraph(text, BODY))
            story.append(Spacer(1, 6))
            # A scene-break numeral in BODY font, mid-chapter: not a chapter.
            if ci == 1 and start == 51:
                story.append(Paragraph("II.", BODY))
                story.append(Spacer(1, 6))
    SimpleDocTemplate(str(path), pagesize=letter,
                      topMargin=inch, bottomMargin=inch,
                      title="A Synthetic Test Book").build(story)


def add_outline(src: Path, dst: Path, entries: list[tuple[str, int]]) -> None:
    """Copy a PDF and give it a top-level outline of (title, 0-based page)."""
    writer = PdfWriter(clone_from=str(src))
    for title, page in entries:
        writer.add_outline_item(title=title, page_number=page)
    writer.write(str(dst))


def build_plain_pdf(path: Path, n_pages: int) -> None:
    """Body text only: no outline and no large headings."""
    story = []
    for page in range(1, n_pages + 1):
        story.append(Paragraph(f"Page {page} has a sentence of plain body text.", BODY))
        story.append(PageBreak())
    SimpleDocTemplate(str(path), pagesize=letter).build(story[:-1])


# The test book's chapters start on pages 0, 4, 6 and 8 (0-based). This outline
# starts one page in (so page 0 becomes front matter) and includes two
# navigation entries that must be dropped.
OUTLINE = [("Getting Started", 1), ("Contents", 4), ("Chapter 2 Branching", 6), ("Index", 9)]


@pytest.fixture(scope="session")
def test_pdf(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("pdf") / "test-book.pdf"
    build_test_pdf(path)
    return path


@pytest.fixture(scope="session")
def book(test_pdf):
    return parse_pdf(test_pdf)


@pytest.fixture(scope="session")
def chunked(book):
    return chunk_book(book)


@pytest.fixture(scope="session")
def outlined_book(test_pdf, tmp_path_factory):
    path = tmp_path_factory.mktemp("pdf") / "outlined.pdf"
    add_outline(test_pdf, path, OUTLINE)
    return parse_pdf(path)


@pytest.fixture(scope="session")
def plain_pdf(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("pdf") / "plain.pdf"
    build_plain_pdf(path, n_pages=45)
    return path


@pytest.fixture(scope="session")
def plain_book(plain_pdf):
    return parse_pdf(plain_pdf)
