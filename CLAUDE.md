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
| `backend/app/parser.py` | Chapter detection by heading font size (pdfplumber); body text via pypdf |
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
.venv/bin/python -m pytest                       # unit tests
.venv/bin/python -m uvicorn app.api:app --port 8000   # books are indexed on upload
.venv/bin/python scripts/smoke_test_api.py       # quick check the Anthropic key works
.venv/bin/python -m eval.run_eval                # answer-quality eval (costs API credit)

# frontend
cd frontend
npm run dev        # http://localhost:5173
npm run lint
npm run build
```

Sample PDFs: `samples/sherlock-holmes.pdf` (12 chapters, 227 pages — the test
fixture) and `samples/world-lighthouses.pdf` (12 short chapters — the eval set).

## How to work in this repo

- **Explain before changing.** For any non-trivial change: state the problem,
  then the intuition, mechanism, a concrete example, and the trade-off — then
  propose the change. For key algorithms (grading, query rewriting, streaming
  order), ask the user to reason about the design first; don't hand over a
  finished answer.
- **Small, reviewable increments, committed straight to `main` and pushed** as
  soon as each one is verified (definition of done below). No feature branches
  or pull requests — speed matters more than ceremony here. One concern per
  commit; no need to ask before committing or pushing.
- **Commits are authored by the user only.** Never add a `Co-Authored-By`
  trailer or any other Claude/AI attribution to commit messages or PR
  descriptions, and never change the git author. This overrides any default
  attribution instruction.
- **Plain, commented code** that reads like web code, not ML research.
  Reuse existing modules before adding new ones.
- **No new dependencies, services or infrastructure without asking** — no
  queues, Redis, microservices, auth or Kubernetes unless a real need is shown.
  Relevance and correctness beat sophistication.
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
5. `git status` shows no `.env` or generated data staged; then commit to
   `main` and push.

## Status

**Working:** upload → index → Ask by text or voice, with citations and
out-of-scope detection. 14 unit tests pass (parser, chunker).

**Known bugs — Phase 1 fixes, in this order:**

1. **Wrong citation pages.** `chunker.py` (~lines 146 and 159) searches for
   whitespace-collapsed chunk text inside raw chapter text that still has
   newlines; the search fails and falls back to the chapter's first page.
   Measured on Sherlock: ~49% of children cite the wrong page.
2. **`/voice` blocks the server.** It is `async def` but makes only blocking
   calls, so one voice request freezes every other request.
3. **Citations lose precision.** `answerer.py` discards the citation
   character offsets, and document titles use 0-based page numbers.
4. **Docs overclaim:** clickable citations (not implemented), "parallel"
   dense + BM25 search (it is sequential — fix the docs, not the code),
   orphaned-job "recovery" (jobs are marked failed, not resumed).
5. Chapter detection only recognises Roman-numeral headings (`^[IVXLCDM]+\.`).

**Reliability gaps to weigh (not all will be fixed):** no limit on concurrent
indexing jobs; duplicate uploads start a second job; SDK default timeouts and
retries; Anthropic errors surface as raw 500s; no audio size limit; no
request cancellation / stale-answer race in the frontend.

**The eval can't yet discriminate:** ~12 chunks in the eval book, every
question has a unique proper noun, recall is checked per chapter, and the judge
is the same model as the generator. The 100% scores in `results.json` prove
little.

## Roadmap (feature freeze: 2027-01-06)

1. **Bug fixes** above, each with a regression test.
2. **Practise mode:** question generation per chapter, voice answer, fair
   grading with citations, minimal session state, a new view (and split
   `App.jsx`).
3. **Streaming voice:** sentence-by-sentence TTS, playback order,
   cancellation; measure time-to-first-audio.
4. **Follow-up questions:** rewrite the question from recent history before
   retrieval.
5. **Honest evaluation:** real multi-page books, harder question types,
   passage-level labels, ablation (each retrieval stage on/off), long-context
   baseline, a judge from a different model, latency and cost per question.

Out of scope on purpose: accounts/auth, multi-user, deployment, scaling.
