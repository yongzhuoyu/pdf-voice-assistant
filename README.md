# Ask the Book — a spoken study partner for your own reading

Upload a PDF, then study it by talking. Ask the book a question out loud and
hear an answer that comes only from the book, with the chapter and page it came
from. Or let the book ask *you*: answer out loud and get feedback checked
against the actual passages.

## Why

When you study with a general-purpose AI, two things slow you down:

1. **Typing.** Talking is much faster than typing out questions and answers.
2. **Trust.** A general model answers from what it already knows, not from
   *your* textbook or notes, so you can't tell whether its explanation, or its
   verdict on your answer, matches what your material actually says.

Ask the Book tackles both. You interact by voice, and every answer and every
piece of feedback is grounded in the document you uploaded, with citations you
can check.

## Modes

| Mode | What happens | Status |
|---|---|---|
| **Ask** | You ask a question by voice or text. The app finds the relevant passages and answers only from them, citing chapter and page. If the book doesn't cover it, it says so instead of guessing. Ask by voice and the answer is read aloud while it is still being written. You can ask follow-ups. | Working |
| **Practise** | The app asks you a question about a chapter. You answer out loud or by typing. It checks your answer against the passage, gives a hint and a second try, then shows what you got right, what you missed, and the page to read. Passages you got wrong come back sooner. | Working |

---

## How it works

```mermaid
flowchart LR
    mic([Your voice]) --> asr[Speech to text<br/>Deepgram]
    asr --> rag[Retrieve passages<br/>+ grounded answer]
    rag --> tts[Text to speech<br/>Deepgram]
    tts --> spk([Spoken reply<br/>+ citations])
```

Answer quality depends on finding the right passages, so retrieval is built
in stages:

```
question -> dense (semantic) + BM25 (keyword) search -> Reciprocal Rank Fusion
         -> cross-encoder rerank, fused with the semantic order
         -> expand to surrounding passage
         -> Claude with native citations -> grounded answer
```

- **Chapter-aware parsing.** Chapters come from the PDF's outline when it has
  one, else from large-font headings, else from page blocks, so passages
  carry chapter and page metadata for citations.
- **Parent-child chunks.** Small passages are searched for precision; the
  larger surrounding passage is given to the model for context.
- **Contextual Retrieval.** Before indexing, each passage gets a short
  generated sentence situating it in its chapter (following Anthropic's
  published technique), so passages like "he denied everything" stay findable.
- **Hybrid search + reranking.** Semantic and keyword search fail in opposite
  ways, so both run and their rankings are fused. A cross-encoder then adjusts
  the order, which was [measured, not assumed](docs/adr/0014-fuse-reranker-with-dense.md).
- **Grounded generation.** Passages are sent to Claude as citable documents;
  answers are tied back to chapter and page.
- **Grading you can check.** In Practise mode Claude marks each key point as
  covered, missing or contradicted, and a fixed rule in code turns that into the
  verdict. If you disagree, you can say so.

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Reasoning behind each
choice: [docs/adr/](docs/adr/).

---

## Quickstart

**Prerequisites:** Python **3.12+**, Node 18+, an
[Anthropic](https://console.anthropic.com/) API key, a
[Deepgram](https://console.deepgram.com/) API key and a
[Gemini](https://aistudio.google.com/apikey) API key.

### Backend

```bash
cd backend
python3.12 -m venv .venv          # use 3.12 explicitly; macOS's default python3 may be 3.9
.venv/bin/pip install -r requirements.txt
cp .env.example .env              # then add your three keys to .env
source .venv/bin/activate
fastapi dev --reload-dir app     # API on http://localhost:8000; restarts when app/ code changes
```

The first start downloads the reranker model weights, so it takes a moment.
`GET http://localhost:8000/health` should return `{"status":"ok"}`.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open the URL Vite prints (usually `http://localhost:5173`).

---

## Usage

1. **Add a book.** Upload a PDF. Two real technical books are in
   [`samples/`](samples/): *Pro Git* and OpenStax's *Introduction to Python
   Programming*. Indexing a full book takes several minutes on Gemini's free tier, which also
   allows only 1,000 passages a day (these two have 1,180), so index them
   before you need them.
2. **Ask.** Click the microphone and speak, or type. Try *"What does git
   rebase do?"*
3. **Check the source.** Each answer lists the chapter, pages and quoted text it
   relied on.
4. **Ask something the book doesn't cover** (e.g. *"How tall is the Burj
   Khalifa?"*) and it declines rather than guessing.
5. **Practise.** Switch to Practise, pick a chapter and answer the question. Your
   words appear as text first, so you can correct them before they are checked.

---

## Testing

```bash
cd backend
source .venv/bin/activate
python -m pytest -q               # backend tests; no network or keys needed
python -m eval.run_retrieval      # is the right passage found?
python -m eval.run_eval           # are the answers right? (costs Claude credit)
python -m eval.run_grading_eval   # is Practise grading fair? (costs Claude credit)

cd ../frontend && npm test        # frontend tests
```

On questions written for the two sample books, the right passage was among the
five sent to Claude for 84 of 84, and Practise grading gave the right verdict
for 35 of 35 answers. Both sets are small and written by one author.

Strategy, results and their limits: [docs/TESTING.md](docs/TESTING.md).

---

## Known limitations

- **Scanned PDFs** (images of pages, with no text layer) are not supported.
- **Page numbers are the PDF viewer's**, counted from the first page of the
  file; the number printed on the page can differ (page 91 of the OpenStax PDF
  is printed as 81).
- **Your text is sent to outside services:** passages to Anthropic and Google,
  and answers to Deepgram for speech. On Gemini's free tier, Google may use it
  to improve its products.
- **The evaluation is small and only partly finished:** 42 of 60 answers have
  been marked. See [docs/TESTING.md](docs/TESTING.md).
- **"Say that more simply" is treated as a new question,** because Claude does not
  see its earlier answers.
- **Practise forgets an unanswered question** if the server restarts. Your review
  history is kept.

---

## Documentation

| Document | Contents |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System structure, the indexing, Ask and Practise flows, the retrieval pipeline |
| [docs/adr/](docs/adr/) | Architecture Decision Records: each major choice, its context and consequences |
| [docs/TESTING.md](docs/TESTING.md) | Testing strategy and evaluation results |
| [docs/AI_WORKFLOW.md](docs/AI_WORKFLOW.md) | How the project was built with an AI coding assistant |

## Project layout

```
backend/    FastAPI backend: indexing, search, answers, practice, voice
  app/      one module per job; see the table in docs/ARCHITECTURE.md
  eval/     search, answer and grading evaluations
  tests/    automated tests
  scripts/  API key smoke test, re-embedding, voice timing
frontend/   React + Vite app: views, hooks, components
samples/    demo PDFs
docs/       architecture, ADRs, testing, AI workflow
```

API keys live in `backend/.env`, which is gitignored; never commit them.
