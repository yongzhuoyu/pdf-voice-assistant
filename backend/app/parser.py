"""Split a PDF into chapters, keeping each page's text for citations.

Chapters are found by heading font size; see docs/ARCHITECTURE.md for why.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
from pypdf import PdfReader

# A chapter heading looks like "VII. SOME TITLE".
_HEADING_RE = re.compile(r"^[IVXLCDM]+\.\s")

# Heading text must be at least this many points larger than body text.
_HEADING_SIZE_MARGIN = 4.0

# Placeholder titles some PDF generators put in the metadata.
_JUNK_TITLES = {"(anonymous)", "untitled", "unknown"}


@dataclass
class Chapter:
    number: str                # e.g. "VII"
    index: int                 # 1-based position in the book
    title: str
    start_page: int            # 0-based
    end_page: int = -1         # 0-based, inclusive; set once all chapters are found
    page_texts: list[tuple[int, str]] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(text for _, text in self.page_texts)


@dataclass
class ParsedBook:
    title: str
    chapters: list[Chapter]
    n_pages: int


def parse_pdf(pdf_path: str | Path, *, fallback_title: str | None = None) -> ParsedBook:
    """Parse a PDF into chapters with page ranges and per-page text.

    Raises ValueError if no chapter headings are found.
    """
    pdf_path = str(pdf_path)
    chapters = _find_chapter_starts(pdf_path)
    if not chapters:
        raise ValueError(
            "No chapter headings detected. This PDF may not visually distinguish "
            "headings by font size; consider an outline- or TOC-based parser."
        )

    # pypdf for the text itself: faster than pdfplumber, and it is what the rest
    # of the pipeline indexes.
    reader = PdfReader(pdf_path)
    pages = [page.extract_text() or "" for page in reader.pages]
    _assign_pages(chapters, pages)

    title = _book_title(reader, pdf_path, fallback_title)
    return ParsedBook(title=title, chapters=chapters, n_pages=len(pages))


def _find_chapter_starts(pdf_path: str) -> list[Chapter]:
    # pdfplumber, because it exposes each character's font size; pypdf does not.
    chapters: list[Chapter] = []
    with pdfplumber.open(pdf_path) as pdf:
        min_size = _body_font_size(pdf) + _HEADING_SIZE_MARGIN
        for page_no, page in enumerate(pdf.pages):
            heading = _heading_on_page(page, min_size)
            parts = _split_number_title(heading) if heading else None
            if parts:
                number, title = parts
                chapters.append(Chapter(number=number, index=len(chapters) + 1,
                                        title=title, start_page=page_no))
    return chapters


def _assign_pages(chapters: list[Chapter], pages: list[str]) -> None:
    """Each chapter runs until the page before the next chapter starts."""
    for i, chapter in enumerate(chapters):
        is_last = i + 1 == len(chapters)
        chapter.end_page = len(pages) - 1 if is_last else chapters[i + 1].start_page - 1
        chapter.page_texts = [(p, pages[p]) for p in range(chapter.start_page, chapter.end_page + 1)]


def _body_font_size(pdf: pdfplumber.PDF) -> float:
    """The most common character size on the first 10 pages."""
    sizes = [round(char["size"], 1) for page in pdf.pages[:10] for char in page.chars]
    return statistics.mode(sizes) if sizes else 11.0


def _heading_on_page(page: pdfplumber.page.Page, min_size: float) -> str | None:
    """Join every large-font character on the page into one heading string."""
    big_chars = [char for char in page.chars if char["size"] >= min_size]

    # Group by line, top to bottom, so a heading that wraps onto two lines
    # comes back as one title.
    lines: dict[int, list[dict]] = {}
    for char in big_chars:
        lines.setdefault(round(char["top"]), []).append(char)
    line_texts = [
        "".join(char["text"] for char in sorted(lines[top], key=lambda c: c["x0"]))
        for top in sorted(lines)
    ]

    heading = re.sub(r"\s+", " ", " ".join(line_texts)).strip()
    return heading or None


def _split_number_title(heading: str) -> tuple[str, str] | None:
    """'VII. THE TITLE' -> ('VII', 'THE TITLE'); None if it isn't a heading."""
    if not _HEADING_RE.match(heading):
        return None
    number, _, title = heading.partition(".")
    return number.strip(), title.strip()


def _book_title(reader: PdfReader, pdf_path: str, fallback_title: str | None) -> str:
    """PDF metadata title, else the caller's fallback, else the file name."""
    try:
        meta_title = (reader.metadata.title or "").strip() if reader.metadata else ""
    except Exception:  # malformed metadata should not fail the whole upload
        meta_title = ""
    if meta_title and meta_title.lower() not in _JUNK_TITLES:
        return meta_title
    if fallback_title:
        return fallback_title
    stem = Path(pdf_path).stem.replace("_", " ").replace("-", " ").strip()
    return stem.title() if stem else "Untitled Document"
