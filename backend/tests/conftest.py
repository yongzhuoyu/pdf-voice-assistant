"""
Shared fixtures: build a small synthetic book, then parse and chunk it once per
test session.

Why synthetic instead of a real sample book: unit tests should be fast, should
not depend on files that may change, and should contain *exactly* the tricky
cases we want to check — nothing more. Because we write the PDF ourselves, we
know the right answer for every test:

  - 4 chapters with large-font headings "I." to "IV."
  - Chapter I spans three pages and contains a body-font "II." scene break,
    which must NOT be detected as a chapter (only large-font headings count).
  - Chapter III has a heading long enough to wrap onto two lines; the parser
    must reassemble it into one title.
  - Chapter IV's heading contains an apostrophe.
  - Every sentence names its own chapter and sequence number, so a test can
    tell exactly which text belongs where.
"""

import sys
from pathlib import Path

import pytest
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
