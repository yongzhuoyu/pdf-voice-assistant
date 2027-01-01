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
- **Practise mode** (working): the app asks *you* a question about a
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
| `backend/app/embedder.py` | Text → vectors: Gemini, or the local model via `config.EMBED_MODEL` (ADR 0009) |
| `backend/app/indexer.py` | Chroma (dense) + BM25 over contextualised text |
| `backend/app/retriever.py` | Dense + BM25 → RRF (k=60) → cross-encoder rerank → RRF with dense again (ADR 0014) → parents → top 5 |
| `backend/app/followup.py` | Haiku rewrites a follow-up so it can be searched on its own (ADR 0013) |
| `backend/app/answerer.py` | Opus answers with native citations; `[ANSWERED]`/`[NOT_IN_BOOK]` tag for out-of-scope |
| `backend/app/grading.py`, `practise.py`, `weak_spots.py` | Practise: key points and grading (ADR 0011); one question's life; review boxes in `practise.json` |
| `backend/app/suggestions.py` | Starter questions per document |
| `backend/app/voice.py` | Deepgram Nova (ASR) + Aura (TTS) over REST; TTS behind a `Synthesizer` protocol |
| `backend/app/library.py`, `store.py` | Document registry (atomic JSON) + per-document chunk store; background indexing threads |
| `backend/app/api.py` | FastAPI: `/health`, `/documents` (GET/POST), `/documents/{id}` (GET/DELETE), `/documents/{id}/open`, and `/ask/stream`, `/voice/stream` as JSON Lines (ADR 0012) |
| `backend/app/practise_api.py`, `speech_api.py` | `/practise/*`; `/transcribe` and `/speak` |
| `backend/app/config.py` | Every model name, limit and tuning knob |
| `frontend/src/` | React + Vite. `App.jsx` (shell), `views/` (Ask, Practise), `hooks/` (state and requests), `components/`, `api.js`; map in `frontend/README.md` |
| `backend/eval/` | `run_retrieval.py`, `run_eval.py`, `run_grading_eval.py` and their question sets |
| `docs/` | `ARCHITECTURE.md`, `TESTING.md`, `AI_WORKFLOW.md`, ADRs 0001–0014 |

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
python scripts/reembed.py                        # re-embed all books after changing EMBED_MODEL
python -m eval.run_retrieval                     # is the right passage found? (no Claude cost)
python -m eval.run_eval                          # are answers right? (Claude credit; cached)
python -m eval.run_grading_eval                  # is grading fair? (Claude credit)

# frontend
cd frontend
npm run dev        # http://localhost:5173
npm test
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

1. A regression test for the bug or behaviour (pytest; frontend: Vitest).
2. `pytest` passes; `npm test`, lint and build pass if the frontend changed.
3. Docs that describe the changed behaviour are updated (README, ARCHITECTURE,
   ADR, TESTING).
4. "Status" below is updated.
5. `git status` shows no `.env`, PDFs or generated data staged; then ask the
   user, commit to `main` and push.

## Status

**Working (2027-01-01):** upload → index → Ask (streamed text and speech,
follow-ups, citations, out-of-scope) and Practise (question, hint, retry,
verdict, override, spaced reviews). 142 backend and 47 frontend tests pass. Full
run in Chromium with the real services passed, with a recorded voice as microphone,
including interruptions, uploads during use and a server restart; typed questions
and Practise audio also in WebKit.

**Embeddings:** both sample books are on Gemini (ADR 0009) since 2027-01-01.

**Evaluation** (details and limits in `docs/TESTING.md`): right passage in the
top five for 52 of 52 questions and 32 of 32 new ones; grading 35 of 35; answers
36 of 38 correct, from 42 of 60 questions run.

**Left to do:** the other 18 answers and the whole-book comparison (about $3 of
Claude credit); try a real microphone, Safari and a small live upload.

**Known limits:** page numbers shown are the PDF's, not the printed ones.
Questions share Gemini's per-minute limit with any indexing in progress. The
"not covered" banner does not show if Claude declines but quotes a passing
mention. "Say that more simply" is treated as a new question. Nothing is due for
review until the day after it was practised.

## Roadmap (feature freeze: 2027-01-06)

Phases 1–5 (bug fixes, Practise, streaming voice, follow-ups, evaluation) are
built. Until the freeze: the items under "Left to do", and bugs found while
reading the code. Nothing new.

Out of scope on purpose: accounts/auth, multi-user, deployment, scaling.
