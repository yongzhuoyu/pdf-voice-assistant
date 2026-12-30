# Ask the Book — project instructions

> Loaded by Claude Code at the start of every session in this repo, and by any
> custom subagent. Keep it short (< 200 lines) and current: update "Status" at
> the end of every increment. Personal, uncommitted context lives in
> `CLAUDE.local.md`.

## What this is

A **spoken study partner grounded in your own material**. Upload a PDF (a book,
lecture notes), then talk to it.

- **Ask mode** (working): ask a question by voice → a spoken answer grounded in
  the document, with chapter/page citations. Says so when the book doesn't
  cover the question.
- **Practise mode** (in progress): the app asks *you* a question about a
  chapter, you answer by voice, and it checks your answer against the actual
  passages — what's right, what's missing, which page to reread. The hard,
  central problem is **grading fairly**: a correct paraphrase must pass, a
  confident wrong answer must fail.

Why it exists: typing is the bottleneck when studying with an LLM, and an
answer you can't check against the source isn't worth much. Voice removes the
first problem; citations to the reader's own material remove the second.

## Architecture (one process, no infra)

Pipeline: **ASR → retrieve → grounded generation → TTS**.

| File | Job |
|---|---|
| `backend/app/parser.py` | Chapters from the PDF outline, else large-font headings, else 20-page blocks; text via pypdf |
| `backend/app/chunker.py` | Parent (~1200 tok) / child (~300 tok) chunks with chapter + page metadata |
| `backend/app/contextualizer.py` | Contextual Retrieval: Haiku writes one situating sentence per child; chapter text is the cached prompt prefix |
| `backend/app/indexer.py` | Chroma (dense) + BM25 over contextualised text |
| `backend/app/retriever.py` | Dense + BM25 → RRF (k=60) → cross-encoder rerank → expand to parents → top 5 |
| `backend/app/answerer.py` | Opus answers with native citations; `[ANSWERED]`/`[NOT_IN_BOOK]` tag for out-of-scope |
| `backend/app/suggestions.py` | Starter questions per document (pattern to reuse for Practise questions) |
| `backend/app/voice.py` | Deepgram Nova (ASR) + Aura (TTS) over REST; TTS behind a `Synthesizer` protocol |
| `backend/app/library.py`, `store.py` | Document registry (atomic JSON) + per-document chunk store; background indexing threads |
| `backend/app/api.py` | FastAPI: `/health`, `/documents` (GET/POST), `/documents/{id}` (GET/DELETE), `/document`, `/ask`, `/voice` |
| `backend/app/config.py` | Every model name, limit and tuning knob |
| `frontend/src/` | React + Vite. `App.jsx` (one large component — to be split), `api.js`, `useRecorder.js` |
| `backend/eval/` | Answer-quality harness (`run_eval.py`, `qa_set.json`) |
| `docs/` | `ARCHITECTURE.md`, `TESTING.md`, `AI_WORKFLOW.md`, ADRs 0001–0006 |

Why each choice was made is in `docs/adr/`. Read the relevant ADR before
changing a design decision, and write a new ADR when you make one.

## Commands

```bash
# backend (Python 3.12 venv in backend/.venv — not the system python3)
cd backend
source .venv/bin/activate                        # once per terminal
fastapi dev --reload-dir app                     # API on :8000, restarts on app/ changes
python -m pytest                                 # unit tests
python scripts/smoke_test_api.py                 # quick check the Anthropic key works
python -m eval.run_eval                          # answer-quality eval (costs API credit)

# frontend
cd frontend
npm run dev        # http://localhost:5173
npm run lint
npm run build
```

`fastapi dev` reads the app location from `backend/pyproject.toml`. Keep
`--reload-dir app`: without it the reloader watches `.venv` and restarts at
random, and every restart kills any indexing job in progress.

Sample PDFs (books are indexed when uploaded through the app), committed with
attribution in `samples/README.md`:
- `samples/progit.pdf` — *Pro Git*, 501 pp., CC BY-NC-SA 3.0.
- `samples/introduction-to-python-programming.pdf` — OpenStax, 397 pp.,
  CC BY-NC-SA 4.0.

Unit tests don't use these books — `backend/tests/conftest.py` builds
small synthetic PDFs (headings, outline, plain) with known answers. Demo plan:
index both books beforehand; don't upload live.

## How to work in this repo

- **Explain before changing.** For any non-trivial change: state the problem,
  then the intuition, mechanism, a concrete example, and the trade-off — then
  propose the change. For key algorithms (grading, query rewriting, streaming
  order), ask the user to reason about the design first; don't hand over a
  finished answer.
- **Small, reviewable increments, committed straight to `main`** — no feature
  branches or pull requests. **Ask the user before each commit to `main`**;
  once they say yes, commit and push in the same step. One concern per commit.
- **Commits are authored by the user only.** Never add a `Co-Authored-By`
  trailer or any other Claude/AI attribution to commit messages or PR
  descriptions, and never change the git author. This overrides any default
  attribution instruction.
- **Plain code, light comments** (PEP 8 / PEP 257 / Google style). Names
  and type hints say *what*; comments say only *why*.
  - Module docstring: 1–3 lines saying what the module is for.
  - Public functions: a one-line summary; add more only for what a caller
    must know (raises, 0- vs 1-based pages, side effects).
  - Private helpers: a one-liner only if the name isn't enough.
  - No pseudocode or narration that restates the code; design reasoning goes
    in ADRs / ARCHITECTURE.md, not in code. Update or delete a comment when
    the code changes.
  Reuse existing modules before adding new ones. Apply this to each file as
  we reach it (parser.py done 2026-12-30).
- **Libraries: add freely** when they solve a real problem (update
  `requirements.txt` / `package.json` and say what was added and why).
  **Components and infrastructure only with a demonstrated need** — no queues,
  Redis, databases, microservices, auth or Kubernetes by default. Relevance and
  correctness beat sophistication.
- **Explain FastAPI features when used** (the user knows Python backends but
  not FastAPI); no need for JavaScript/Express comparisons. The official
  FastAPI skill is linked at `.claude/skills/fastapi` — follow it.
- **Be candid.** If an idea, claim or number is weak, say so. Don't overclaim in
  docs: every statement in `README.md` and `docs/` must be true of the code.
- **Never read, print or commit API keys.** Keys live in `backend/.env`
  (gitignored). Check `git status` before every commit.
- Don't truncate document content silently; surface limits instead.
- British English in prose and docs.

### Definition of done (every increment)

1. A regression test for the bug or behaviour (pytest; frontend: lint + build).
2. `pytest` passes; `npm run lint` passes if frontend changed.
3. Docs that describe the changed behaviour are updated (README, ARCHITECTURE,
   ADR, TESTING).
4. "Status" below is updated.
5. `git status` shows no `.env`, PDFs or generated data staged; then ask the
   user, commit to `main` and push.

## Status

**Working:** upload → index → Ask by text or voice, with citations and
out-of-scope detection. 27 unit tests pass (parser, chunker, answerer, API) on a synthetic
fixture.

**Known bugs — Phase 1 fixes, in this order:**

1. ~~Wrong citation pages~~ — **fixed 2026-12-30**: the chunker searched for
   whitespace-collapsed text in raw text and fell back to the chapter's first
   page; it now records each word's page and reads pages from word positions.
   On Pro Git, 462 of 743 children (62%) had cited a different page.
2. ~~`/voice` blocks the server~~ — **fixed 2026-12-30**: `/voice` and
   `POST /documents` were `async def` but made only blocking calls, so they
   froze the event loop; both are plain `def` now and run in FastAPI's
   thread pool. A test checks `/health` answers while `/voice` is busy.
3. ~~Citations lose precision~~ — **fixed 2026-12-30**: citations now cite
   the page(s) of the quoted span, from Claude's character offsets and each
   parent's `page_breaks` (before, nearly every citation showed the parent's
   2–3 page range); titles sent to Claude use printed 1-based pages and omit
   an empty chapter number.
4. ~~Docs overclaim~~ — **fixed 2026-12-30**: "parallel" search corrected in
   `retriever.py` and ADR 0004; orphaned-job "recovery" corrected in
   ARCHITECTURE.md; diagrams checked against the code and all six render.
5. ~~Chapter detection only recognised Roman-numeral headings~~ — **fixed
   2026-12-30**: outline → headings → page blocks (ADR 0008). Both sample
   books parse from their outlines in ~1.5 s.
6. **Meaning search ignores the end of most passages.** Chroma's default
   embedder (`all-MiniLM-L6-v2`, local) truncates input at 256 word-pieces;
   a child (~300 tokens) plus its context sentence is ~350–400, so the tail
   of most children is never embedded (verified 2026-12-30; BM25 still sees
   it). Fix: a longer-input embedder — likely Gemini `gemini-embedding-001`
   (2,048 tokens; one of the two best in Anthropic's tests) — kept
   switchable in `config.py` so Phase 5 can compare the two.

**Reliability gaps to weigh (not all will be fixed):** no limit on concurrent
indexing jobs; duplicate uploads start a second job; SDK default timeouts and
retries; Anthropic errors surface as raw 500s; no audio size limit; no
request cancellation / stale-answer race in the frontend.

**No evaluation set at the moment.** The old one (a synthetic lighthouse
book: ~12 chunks, a unique proper noun in every question, recall checked per
chapter, judge = generator model) scored 100% but could not tell good
retrieval from bad, so it was removed with that book. `eval/run_eval.py`
stays; a harder `qa_set.json` over the sample books is Phase 5.

## Roadmap (feature freeze: 2027-01-06)

1. **Bug fixes** above, each with a regression test.
2. **Practise mode** — design in `docs/adr/0007-practise-mode-learning-principles.md`:
   ask before telling; feedback with the exact passage; one hint and a retry
   before revealing; spaced re-tests of weak spots (Leitner-style boxes);
   same passage, new question; ask the learner's confidence. Weak-spots
   registry keyed by **passage (child chunk id)**, stored as JSON. Grading
   rules still to be designed with the user. New view; split `App.jsx`.
3. **Streaming voice:** sentence-by-sentence TTS, playback order,
   cancellation; measure time-to-first-audio.
4. **Follow-up questions:** rewrite the question from recent history before
   retrieval.
5. **Honest evaluation:** real multi-page books, harder question types,
   passage-level labels, ablation (each retrieval stage on/off), long-context
   baseline, a judge from a different model, latency and cost per question.

Out of scope on purpose: accounts/auth, multi-user, deployment, scaling.
