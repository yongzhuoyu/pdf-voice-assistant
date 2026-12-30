"""Split a PDF into chapters, keeping each page's text for citations.

Chapters come from the PDF's outline (bookmarks) when it has one, else from
large-font headings, else from fixed blocks of pages.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pdfplumber
from pypdf import PdfReader

# Outline entries that are navigation, not content: their pages are dropped.
_NAVIGATION_TITLES = re.compile(r"^(table of )?contents$|^index$", re.IGNORECASE)

# Optional chapter label at the start of a heading or outline title:
# "Chapter 3 Title", or a bare "VII. Title" / "3. Title".
# A bare label needs its dot or colon, so "I Am..." or "A Tour..." are not split.
_LABEL_RE = re.compile(
    r"^(?:(?:chapter|appendix)\s+([IVXLCDM]+|\d+|[A-Z])\b[.:]?\s*"
    r"|([IVXLCDM]+|\d+)[.:]\s+)(?=\S)",
    re.IGNORECASE,
)

# Heading text must be at least this many points larger than body text.
_HEADING_SIZE_MARGIN = 4.0

# Size of each section when a PDF has neither an outline nor headings.
_PAGE_BLOCK_SIZE = 20

# A page number at the start or end of a line: "82  3 • Objects", "Page 5 of 90".
_EDGE_NUMBER_RE = re.compile(r"^(\d+)\b|\b(\d+)(?:\s+of\s+\d+)?$")

# Placeholder titles some PDF generators put in the metadata.
_JUNK_TITLES = {"(anonymous)", "untitled", "unknown"}


@dataclass
class Chapter:
    number: str                # label from the book, e.g. "VII" or "3"; "" if none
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
    structure: str             # where the chapters came from: "outline", "headings" or "pages"


def parse_pdf(pdf_path: str | Path, *, fallback_title: str | None = None) -> ParsedBook:
    """Parse a PDF into chapters with page ranges and per-page text.

    Raises ValueError if no page has any text, as with a scanned book.
    """
    pdf_path = str(pdf_path)
    reader = PdfReader(pdf_path)
    pages = [page.extract_text() or "" for page in reader.pages]
    if not any(text.strip() for text in pages):
        raise ValueError("this PDF has no readable text; it may be a scan (images of pages).")
    pages = _without_running_lines(pages)

    structure = "outline"
    starts = _starts_from_outline(reader)
    if not starts:
        structure = "headings"
        starts = _starts_from_headings(pdf_path)
    if not starts:
        structure = "pages"
        starts = _starts_from_page_blocks(len(pages))

    chapters = _build_chapters(starts, pages)
    title = _book_title(reader, pdf_path, fallback_title)
    return ParsedBook(title=title, chapters=chapters, n_pages=len(pages), structure=structure)


def _without_running_lines(pages: list[str]) -> list[str]:
    """Remove headers, footers and printed page numbers from each page's text.

    Otherwise they land in the middle of sentences that continue overleaf.
    """
    lines = [[line for line in text.split("\n") if line.strip()] for text in pages]

    # The same line at the edge of a quarter of all pages, e.g. a web address.
    edges = Counter(line.strip() for page in lines for line in {*page[:2], *page[-2:]})
    repeated = {line for line, count in edges.items() if count >= max(3, len(pages) / 4)}
    lines = [_strip_edges(page, lambda line: line.strip() in repeated) for page in lines]

    # Printed numbers run a fixed distance behind the PDF's own page count
    # (front matter is often unnumbered). Find that distance, then remove an
    # edge line only if it carries the number expected on that very page.
    offsets = Counter(
        i - number for i, page in enumerate(lines)
        for number in {n for line in page[:1] + page[-1:] for n in _edge_numbers(line)}
    )
    offset, count = offsets.most_common(1)[0] if offsets else (0, 0)
    if count >= max(3, len(pages) / 2):
        lines = [_strip_edges(page, lambda line, i=i: i - offset in _edge_numbers(line), limit=1)
                 for i, page in enumerate(lines)]

    return ["\n".join(page) for page in lines]


def _strip_edges(lines: list[str], is_running: Callable[[str], bool], limit: int = 2) -> list[str]:
    """Drop up to `limit` matching lines from the top and from the bottom."""
    for _ in range(limit):
        if lines and is_running(lines[0]):
            lines = lines[1:]
        if lines and is_running(lines[-1]):
            lines = lines[:-1]
    return lines


def _edge_numbers(line: str) -> set[int]:
    return {int(a or b) for a, b in _EDGE_NUMBER_RE.findall(line.strip())}


# A chapter start: (0-based start page, number, title, keep?). Entries with
# keep=False still mark where the previous chapter ends, but are dropped.
_Start = tuple[int, str, str, bool]


def _starts_from_outline(reader: PdfReader) -> list[_Start]:
    try:
        outline = reader.outline
    except Exception:  # a damaged outline should fall back, not fail the upload
        return []
    # Some tools put every chapter under one entry for the book itself.
    while len(outline) == 2 and isinstance(outline[1], list):
        outline = outline[1]
    starts: list[_Start] = []
    for entry in outline:
        if isinstance(entry, list):      # nested sub-sections: chapters only
            continue
        page = reader.get_destination_page_number(entry)
        if page is None:
            continue
        title = entry.title.strip()
        number, title = _split_label(title)
        starts.append((page, number, title, not _NAVIGATION_TITLES.match(title)))
    starts.sort(key=lambda s: s[0])
    return starts


def _starts_from_headings(pdf_path: str) -> list[_Start]:
    # pdfplumber, because it exposes each character's font size; pypdf does not.
    starts: list[_Start] = []
    with pdfplumber.open(pdf_path) as pdf:
        min_size = _body_font_size(pdf) + _HEADING_SIZE_MARGIN
        for page_no, page in enumerate(pdf.pages):
            heading = _heading_on_page(page, min_size)
            number, title = _split_label(heading) if heading else ("", "")
            if number:  # only labelled headings: unlabelled big text is often a caption
                starts.append((page_no, number, title, True))
    return starts


def _starts_from_page_blocks(n_pages: int) -> list[_Start]:
    return [
        (start, "", f"Pages {start + 1}–{min(start + _PAGE_BLOCK_SIZE, n_pages)}", True)
        for start in range(0, n_pages, _PAGE_BLOCK_SIZE)
    ]


def _build_chapters(starts: list[_Start], pages: list[str]) -> list[Chapter]:
    """Each chapter runs until the page before the next start.

    Pages before the first start become a "Front matter" chapter, so no
    content is silently dropped.
    """
    if starts and starts[0][0] > 0:
        starts = [(0, "", "Front matter", True)] + starts

    chapters: list[Chapter] = []
    for i, (start, number, title, keep) in enumerate(starts):
        end = starts[i + 1][0] - 1 if i + 1 < len(starts) else len(pages) - 1
        page_texts = [(p, pages[p]) for p in range(start, end + 1)]
        has_text = any(text.strip() for _, text in page_texts)
        if keep and has_text:  # skip navigation entries and empty ones (e.g. a cover image)
            chapters.append(Chapter(number=number, index=len(chapters) + 1, title=title,
                                    start_page=start, end_page=end, page_texts=page_texts))
    return chapters


def _split_label(title: str) -> tuple[str, str]:
    """'Chapter 3 Loops' -> ('3', 'Loops'); 'Getting Started' -> ('', 'Getting Started').

    Appendices keep their full title ("Appendix A: ...") and get no number, so
    they are never shown as "Chapter A".
    """
    match = _LABEL_RE.match(title)
    if not match or title.lower().startswith("appendix"):
        return "", title
    label = match.group(1) or match.group(2)
    return label.upper(), title[match.end():].strip()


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
