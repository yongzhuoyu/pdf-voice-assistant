# Testing & Acceptance Strategy

This project uses four layers of testing, because each proves something the others cannot:

| Layer | Proves | Where |
|---|---|---|
| **Unit tests** | The deterministic building blocks are correct (chapter detection, chunk boundaries). | `backend/tests/` |
| **Integration** | The ingestion pipeline runs end-to-end and produces a queryable index. | eval harness setup + manual upload |
| **End-to-end** | The live HTTP API behaves correctly across the real request paths. | manual API drive (documented below) |
| **Answer-quality evaluation** | Retrieval and generation are *genuinely usable* — measured, not asserted. | `backend/eval/` |

The key idea: a green unit suite proves the chunker splits text correctly. It
does **not** prove the system answers questions well. That is what the
answer-quality evaluation is for.

---

## 1. Unit tests

Fast, deterministic, no network or API keys. They cover the two stages where a
subtle bug would silently degrade every downstream answer: **chapter detection**
and **chunking**.

**Parser (18 tests)**, one generated PDF per detection method:
- *Outline* — the outline wins over headings; titles and "Chapter N" labels
  are read correctly; "Contents" and "Index" are dropped but still end the
  chapter before them; pages before the first entry become front matter.
- *Headings* — exactly the right chapters, contiguous page ranges that cover
  the book, headings that wrap across lines, apostrophes in titles, each
  chapter's text inside that chapter, and scene-break numerals *not* taken for
  headings.
- *Page blocks* — a PDF with neither is split into 20-page blocks.
- *Edge cases* — chapters nested under one entry for the book are found; a PDF
  with no text (a scan) is rejected with a clear reason.
- *Running lines* — headers, footers and printed page numbers are removed; a
  body line that ends in some other number, or repeats on a few pages, stays.

**Chunker (7 tests)** — every child chunk links back to a real parent, child
page numbers fall within their chapter's range, chunk sizes land near the target,
the packer never exceeds the max token budget, the sentence splitter keeps its
terminators, and all chunk IDs are unique. A regression test builds a chapter
whose words name their own page, with line breaks inside sentences and a
sentence repeated on every page, and checks that every chunk cites the page
its text is actually on.

**Contextualizer (1 test)** — with a stub in place of the Claude API: each
chapter's first call finishes before the others start, so they can reuse the
cached chapter, and every passage gets a sentence.

**Answerer (5 tests)** — with a stub in place of the Claude API: a quote cites
the page it is on, not its passage's whole range; a quote across a page break
cites both pages; the passage titles Claude sees use 1-based PDF page
numbers and leave out an empty chapter number; a refused question still gets
a reply to show and speak.

**Search and titles (3 tests)** — keyword search returns only passages that
share a word with the question; only ALL-CAPS titles are recased; several
requests can open the vector database at the same moment.

**Library (2 tests)** — books are indexed one at a time, and retrying a failed
book reuses the context sentences already paid for.

**Voice (1 test)** — a long answer is sent to speech in pieces within
Deepgram's 2,000-character limit, with nothing lost.

**Embedder (8 tests)** — with stubs in place of Gemini: passages go out in
batches that fit the free tier's limit and come back in order; questions and passages use different task
types; a rejected key, a used-up daily limit and an unreachable server give
readable errors; an index
is always searched with the model that built it; and a missing key stops
indexing before any paid Claude call.

**API (8 tests)** — with the voice services stubbed, `/health` answers in
under a second while a `/voice` request is blocked inside speech-to-text (it
would wait for it if the route ran on the event loop), and an upload that is
not a readable PDF is rejected with a 400. A failed Claude call or a missing
key reaches the browser as a readable error, and uploading a book that is
already being indexed does not start a second job. If speech fails, the written
answer is still returned; an oversized recording is rejected; and a book can't
be removed while it is being indexed.

Run them:

```bash
cd backend && .venv/bin/python -m pytest -q
```

Expected: **15 passed** in well under a second. The tests don't use a real
book: `tests/conftest.py` builds a small synthetic PDF (4 chapters, 10 pages)
that contains exactly the tricky cases — a body-font "II." scene break inside
chapter I, a heading that wraps onto two lines, an apostrophe — and every
sentence names its chapter, so each test knows the right answer. A
session-scoped fixture parses and chunks it once and shares it across tests.

---

## 2. Integration

The ingestion pipeline is exercised end-to-end whenever a book is indexed: parse
→ chunk → contextualize → build dense + BM25 index. The evaluation harness
(below) rebuilds this pipeline from the sample PDF on every run, so a successful
eval run *is* an integration test of ingestion — if any stage broke, the harness
would fail to produce a queryable index before it ever scored an answer.

Indexing a real book through the live system (upload → background job → ready)
also covers the registry, progress reporting, and per-document Chroma collection.

---

## 3. End-to-end (live API)

The HTTP surface is verified by driving the running server through the real
request paths, exactly as the frontend would. This is the layer that catches
seam bugs unit tests miss — page-number off-by-ones, empty-library handling,
duplicate uploads, the out-of-scope flag.

With the backend running (`uvicorn app.api:app --port 8000`):

| Path | Expected behavior |
|---|---|
| `GET /health` | `{"status":"ok"}`. |
| `GET /document` (empty library) | `{"id":null}` with 200 — an empty library is a valid state, not an error. |
| `POST /documents` (PDF) | Returns an id immediately; status moves `indexing` → `ready`. |
| `POST /documents` (same PDF again) | Returns the existing doc with `duplicate:true`; does not re-index. |
| `GET /document?doc_id=…` | Correct title, chapter list, and page count for *that* book. |
| `POST /ask` (in-scope) | Grounded answer, ≥1 citation, `out_of_scope:false`. |
| `POST /ask` (out-of-scope) | "The book does not cover…", 0 citations, `out_of_scope:true`. |
| `POST /voice` (audio) | Transcript + answer + citations + base64 MP3. |
| `DELETE /documents/{id}` | Removes the registry entry, files, and Chroma collection. |

These were verified manually against a live instance; the table doubles as a
regression checklist.

---

## 4. Answer-quality evaluation (the centerpiece)

`backend/eval/` contains a **RAGAS-style** evaluation harness. It runs a
hand-written question set through the real retrieval + generation pipeline and
scores four metrics — the same dimensions RAGAS measures, computed here without
the heavy RAGAS dependency.

### Metrics

| Metric | What it measures | How it is scored |
|---|---|---|
| **Context recall** | Did retrieval surface the passage that holds the answer? | Deterministic — is the expected chapter in the retrieved top-k? |
| **Answer correctness** | Does the answer convey the right fact? | LLM judge (`config.ANSWER_MODEL`), strict 0/1 verdict. |
| **Faithfulness** | Is every claim supported by the retrieved passages, with nothing invented? | LLM judge. |
| **Out-of-scope accuracy** | For unanswerable questions, did the system refuse instead of hallucinating? | Deterministic — did the `out_of_scope` flag fire? |

Context recall is the purest signal of **retrieval quality** — the stage
everything after it depends on — and it is scored deterministically so it cannot be flattered
by a generous judge. Correctness and faithfulness are semantic ("two centuries"
and "more than 200 years" are both right), so they use a strong model as judge,
which is exactly how RAGAS scores them. Every judged verdict is saved with a
one-line reason in `eval/results.json`, so scores are auditable rather than
opaque.

### The question set

**There is none at the moment, deliberately.** The first set — 12 questions
over a synthetic 12-chapter lighthouse book — scored 100% on every metric, but
it could not tell good retrieval from bad: the book had only about 12 chunks
(so returning 5 of them includes the right chapter by chance about 42% of the
time), every question contained a unique proper noun that keyword search finds
trivially, recall was checked per chapter rather than per passage, and the
judge was the same model as the generator. It was removed together with that
book.

The replacement will run over the two real books in `samples/` with harder
questions, passage-level labels, an ablation of each retrieval stage, a
long-context baseline, and a judge from a different model. The harness
(`eval/run_eval.py`) is unchanged and takes a new `eval/qa_set.json` without
code changes; until one exists it exits with a message.
