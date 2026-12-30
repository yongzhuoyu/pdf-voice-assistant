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
| **Ask** | You ask a question by voice or text. The app finds the relevant passages and answers only from them, citing chapter and page. If the book doesn't cover it, it says so instead of guessing. | Working |
| **Practise** | The app asks you a question about a chapter. You answer out loud. It checks your answer against the source passages and tells you what you got right, what you missed, and where to read. | In progress |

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
         -> cross-encoder rerank -> expand to surrounding passage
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
  ways, so both run, their rankings are fused, and a cross-encoder picks the
  final few.
- **Grounded generation.** Passages are sent to Claude as citable documents;
  answers are tied back to chapter and page.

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

---

## Testing

```bash
cd backend
source .venv/bin/activate
python -m pytest -q       # unit tests (parser + chunker), on a generated test PDF
python -m eval.run_eval   # answer-quality evaluation (needs a question set; see TESTING.md)
```

Strategy and results: [docs/TESTING.md](docs/TESTING.md).

---

## Known limitations

These are being worked on and are stated here rather than hidden:

- **Scanned PDFs** (images of pages, with no text layer) are not supported.
- **Page numbers are the PDF viewer's**, counted from the first page of the
  file; the number printed on the page can differ (page 91 of the OpenStax PDF
  is printed as 81).
- **Your text is sent to outside services:** passages to Anthropic and Google,
  and answers to Deepgram for speech. On Gemini's free tier, Google may use it
  to improve its products.
- **There is no evaluation set yet.** The first one used a short, easy sample
  book and could not tell good retrieval from bad, so it was retired; a harder
  one over the two sample books is in progress.

---

## Documentation

| Document | Contents |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System structure, ingestion and question flows, the retrieval pipeline |
| [docs/adr/](docs/adr/) | Architecture Decision Records: each major choice, its context and consequences |
| [docs/TESTING.md](docs/TESTING.md) | Testing strategy and evaluation results |
| [docs/AI_WORKFLOW.md](docs/AI_WORKFLOW.md) | How the project was built with an AI coding assistant |

## Project layout

```
backend/    FastAPI backend: ingestion, retrieval, answers, voice
  app/      parser, chunker, contextualizer, embedder, indexer, retriever, answerer, voice, api, library
  eval/     answer-quality evaluation harness
  tests/    unit tests
  scripts/  API key smoke test, re-embedding existing books
frontend/   React + Vite app
samples/    demo PDFs
docs/       architecture, ADRs, testing, AI workflow
```

API keys live in `backend/.env`, which is gitignored; never commit them.
