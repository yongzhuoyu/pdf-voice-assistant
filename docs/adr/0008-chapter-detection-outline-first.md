# 0008 — Chapter detection: outline first, then headings, then page blocks

**Status:** Accepted
**Date:** 2026-12-30

## Context

Chapters matter twice: every passage is cited as "chapter, page", and
Practise mode asks about one chapter at a time. The original parser found
chapters only from large-font headings that started with a Roman numeral
("IV. TITLE"). That worked on the two sample PDFs we had generated ourselves,
but both real books we adopted were rejected outright: Pro Git's chapters are
titled like "Getting Started" and OpenStax's like "Chapter 1 Statements". It
also read every character of every page to measure font sizes (7–9 s on a
500-page book before failing), and silently dropped any pages before the first
heading.

Most published PDFs carry an **outline** — the bookmarks shown in a PDF
viewer's sidebar — with each chapter's exact title and start page, chosen by
the publisher. Both sample books have one.

## Decision

Try three methods in order and use the first that finds anything:

1. **Outline.** Top-level entries only (sub-sections stay inside their
   chapter). Navigation entries ("Contents", "Table of Contents", "Index") are
   dropped, but still mark where the previous chapter ends, so their pages do
   not leak into it.
2. **Large-font headings**, for PDFs without an outline: text at least 4 pt
   larger than the body that starts with a label — "IV.", "Chapter 4" or
   "4.". Unlabelled large text is ignored, because it is often a caption or a
   title page.
3. **20-page blocks** ("Pages 1–20", …) when there is no structure at all, so
   an upload never fails for that reason.

Pages before the first chapter become **Front matter** instead of being
dropped; chapters with no text at all (a cover image) are skipped. A chapter
label is stored only when the book gives one ("Chapter 1 Statements" →
number "1"); Pro Git's unnumbered chapters and its appendices get none, and
the UI then shows the title and pages without a "Chapter N".

Before chunking, **running headers, footers and printed page numbers are
removed**, because they otherwise land inside sentences that continue on the
next page. A line at the edge of a page goes if the same line is at the edge of
a quarter of all pages, or if it carries that page's printed number. The parser
works out how far the printed numbers lag behind the PDF's own count, so a line
that merely ends in some other number is kept.

## Consequences

- Both sample books parse, from their outlines, in about 1.5 s each (20 and 18
  chapters).
- Three code paths to test instead of one; each has its own tests on a
  generated PDF (`tests/conftest.py`).
- Front matter such as licences and contributor lists is now indexed. That is
  right for Ask mode (a reader may ask about a preface) but such sections
  should not be quizzed in Practise mode; that filter belongs to Practise.
- If the outline is one entry for the whole book with the chapters nested
  under it, that level is skipped and the nested entries are used.
- Chapters are whole pages: when one starts mid-page, that page belongs to the
  new chapter, and of several entries on one page only the last is kept.
- A PDF with no text at all (a scan) is rejected with that reason.
- An outline can be wrong or partial; we trust it as the publisher's intent.
  Nested outlines are not used for finer sections yet.
