# Architecture

This document explains how the system is built and why it is shaped the way it
is. It covers the high-level structure, the two flows that matter most (indexing
a book and answering a question), and how the retrieval pipeline is put together.

For the *why* behind individual technology choices, see the
[Architecture Decision Records](./adr/). For how it is tested, see
[TESTING.md](./TESTING.md).

---

## 1. System context

At the highest level, the application sits between a person with a PDF and three
external AI services. The user never talks to those services directly; the
backend orchestrates them.

```mermaid
flowchart LR
    user([User<br/>uploads a PDF, asks by voice])

    subgraph app [Ask the Book]
        fe[React frontend<br/>upload, mic, playback]
        be[FastAPI backend<br/>ingestion + retrieval + voice]
    end

    deepgram[Deepgram<br/>speech-to-text and text-to-speech]
    claude[Anthropic Claude<br/>contextualization + grounded answers]
    gemini[Google Gemini<br/>embeddings]
    chroma[(Chroma<br/>local vector store)]

    user -->|browser| fe
    fe -->|HTTP / JSON| be
    be -->|ASR + TTS| deepgram
    be -->|contextualize + answer| claude
    be -->|embed passages + questions| gemini
    be -->|store + search vectors| chroma
```

The boundary that matters: **everything grounded happens server-side.** The
browser records audio and plays it back, but transcription, retrieval, answer
generation, and synthesis all run in the backend, where the document index and
API keys live.

---

## 2. Containers

One level down, the backend is a single FastAPI process with clearly separated
modules. There is no microservice split because the workload does not need one;
the separation is by *responsibility within one process*, which keeps the system
simple to run (`uvicorn app.api:app`) while still being easy to reason about.

```mermaid
flowchart TB
    subgraph frontend [Frontend - React + Vite]
        ui[App.jsx<br/>UI + state]
        rec[useRecorder.js<br/>MediaRecorder wrapper]
        apiClient[api.js<br/>fetch client]
    end

    subgraph backend [Backend - FastAPI]
        api[api.py<br/>HTTP endpoints + retriever cache]
        library[library.py<br/>multi-document registry + indexing jobs]

        subgraph ingest [Ingestion pipeline]
            parser[parser.py<br/>chapter detection]
            chunker[chunker.py<br/>parent-child chunking]
            ctx[contextualizer.py<br/>Contextual Retrieval]
            indexer[indexer.py<br/>dense + BM25 index]
        end

        subgraph query [Query pipeline]
            retriever[retriever.py<br/>hybrid + RRF + rerank]
            answerer[answerer.py<br/>grounded answer + citations]
        end

        embedder[embedder.py<br/>text to vectors]

        suggestions[suggestions.py<br/>starter questions per book]

        voice[voice.py<br/>Deepgram ASR + TTS]
        store[store.py<br/>chunk persistence]
    end

    apiClient -->|/documents, /ask, /voice| api
    api --> library
    api --> retriever
    api --> answerer
    api --> voice
    library --> ingest
    library --> suggestions
    ingest --> store
    ingest --> embedder
    retriever -->|via the index| embedder
    library -->|loads chunks + index back for the retriever| store
```

| Module | Responsibility |
|---|---|
| `api.py` | HTTP surface; owns the per-document retriever cache and request validation. |
| `library.py` | Tracks every uploaded book in a JSON registry; runs indexing in a background thread with progress reporting. |
| `parser.py` | Splits the PDF into chapters: from its outline (bookmarks) if it has one, else from large-font headings, else into 20-page blocks. |
| `chunker.py` | Produces small "child" chunks for matching and larger "parent" spans for context. |
| `contextualizer.py` | Prepends an LLM-generated situating sentence to each chunk (Anthropic Contextual Retrieval). |
| `indexer.py` | Builds the dense (Chroma) and lexical (BM25) indexes over the contextualized text. |
| `embedder.py` | Turns passages and questions into vectors, with Gemini or a local model. |
| `retriever.py` | Hybrid search, Reciprocal Rank Fusion, cross-encoder reranking, parent expansion. |
| `answerer.py` | Sends retrieved passages to Claude with native citations enabled; detects out-of-scope questions. |
| `voice.py` | Deepgram speech-to-text and text-to-speech over REST, behind a pluggable synthesizer interface. |
| `store.py` | Reads and writes the contextualized chunks as JSON, one file per document. |

---

## 3. Flow A — Ingesting a book

Indexing is the expensive, one-time step. It runs in a background thread so the
upload request returns immediately and the UI can poll for progress. The output
is a per-document chunk store plus a Chroma collection that the query pipeline
later reads.

```mermaid
sequenceDiagram
    participant U as Browser
    participant API as api.py
    participant Lib as library.py (background thread)
    participant Claude as Claude (Haiku)
    participant Gemini as Gemini (embeddings)
    participant Store as Chunk store + Chroma

    U->>API: POST /documents (PDF)
    API->>API: validate size + page count, dedup by content hash
    API->>Lib: create document, start indexing thread (one book at a time)
    API-->>U: 200 {id, status: indexing}

    Note over Lib: background thread: each step runs once, in order
    Lib->>Lib: 1. parse PDF -> chapters and pages (outline, headings or page blocks)
    Lib->>Lib: 2. chunk -> parents (~1200 tok) + children (~300 tok)
    Lib->>Claude: 3. contextualize each child (prompt caching)
    Lib->>Store: 4. save chunks
    Lib->>Gemini: 5. embed each contextualized child
    Lib->>Store: 6. store the vectors
    Lib->>Claude: 7. generate starter questions for this book
    Lib->>Lib: mark document ready

    U->>API: GET /documents/{id} (polling)
    API-->>U: {status, progress, stage}
```

The four ingestion stages, in order:

1. **Chapter detection (`parser.py`).** Running headers and printed page
   numbers are removed first. Then three methods, tried in order
   ([ADR-0008](./adr/0008-chapter-detection-outline-first.md)):
   - **The PDF's outline** (its bookmarks): exact chapter titles and start
     pages, chosen by the publisher. "Contents" and "Index" entries are
     dropped; pages before the first entry become "Front matter".
   - **Large-font headings**, for PDFs without an outline: a line at least
     four points larger than body text that starts with a label such as
     "IV.", "Chapter 4" or "4.". Wrapped headings are reassembled; scene-break
     numerals in body font are ignored.
   - **20-page blocks** when neither exists, so an upload never fails for
     lack of structure.

2. **Parent-child chunking (`chunker.py`).** Each chapter is split into small
   child chunks (~300 tokens) and larger parent spans (~1200 tokens). The
   children are what we search; the parents are what the language model reads.
   This resolves the tension between precise matching and sufficient context —
   see [ADR-0003](./adr/0003-parent-child-chunking.md).
   Chunks are cut on sentence boundaries. Every word keeps the page it came
   from, so a chunk's cited page is the page of its first word — exact, with
   no text search.

3. **Contextualization (`contextualizer.py`).** A small model (Claude Haiku)
   writes a one-line situating sentence for each chunk ("This passage is from the
   chapter on the Eddystone lighthouse and describes its 1882 granite rebuild")
   and prepends it before indexing. Prompt caching makes this cheap: the chapter
   text is cached once and reused across all of that chapter's chunks. See
   [ADR-0002](./adr/0002-contextual-retrieval.md).

4. **Indexing (`indexer.py`).** The contextualized text is written into both a
   Chroma vector collection (for semantic search) and an in-memory BM25 index
   (for keyword search). The vectors come from Gemini (`embedder.py`), which
   reads a whole passage; the local alternative reads only its first 256
   word-pieces. See [ADR-0009](./adr/0009-gemini-embeddings.md).

---

## 4. Flow B — Answering a question

Both the text path (`/ask`) and the voice path (`/voice`) share the same
retrieval and generation core. Voice simply wraps it with transcription on the
way in and synthesis on the way out.

```mermaid
sequenceDiagram
    participant U as Browser
    participant API as api.py
    participant DG as Deepgram
    participant R as retriever.py
    participant G as Gemini
    participant A as answerer.py (Claude)

    U->>API: POST /voice (audio) or /ask (text)
    opt voice path
        API->>DG: transcribe audio
        DG-->>API: question text
    end
    API->>R: retrieve(question)
    R->>G: embed the question
    G-->>R: vector
    R->>R: dense + BM25 -> RRF -> rerank -> expand to parents
    R-->>API: top-k parent passages
    API->>A: generate_answer(question, passages)
    A->>A: passages as citable documents, native citations on
    A-->>API: answer text + citations + out_of_scope flag
    opt voice path
        API->>DG: synthesize(answer text)
        DG-->>API: MP3 audio
    end
    API-->>U: answer + citations (+ transcript + audio for voice)
```

The retriever is loaded once per document and cached (`RetrieverCache` in
`api.py`), so repeated questions against the same book reuse the same in-memory
index and the same cross-encoder. The cross-encoder itself is a process-wide
singleton, warmed at startup so the first question does not stall while model
weights load.

---

## 5. The retrieval pipeline in detail

This is the part the assignment weighs most heavily ("naive fixed-size chunking
has limited recall; research current methods"). The design follows Anthropic's
**Contextual Retrieval** work and adds structure the generic approach cannot
assume — namely that a book has chapters and pages.

Every stage below is a known, measurable improvement over naive top-k vector
search:

```mermaid
flowchart TB
    q[Question] --> dense[Dense search<br/>semantic, Chroma<br/>top 20 children]
    q --> bm25[BM25 search<br/>lexical, keywords<br/>top 20 children]
    dense --> rrf[Reciprocal Rank Fusion<br/>merge by rank, not score]
    bm25 --> rrf
    rrf --> rerank[Cross-encoder rerank<br/>reads query + chunk together<br/>best 20 fused candidates]
    rerank --> expand[Parent expansion<br/>child match to its parent span,<br/>duplicates removed]
    expand --> ans[Top 5 parent passages to the LLM]
```

1. **Hybrid search.** Dense (vector) search matches meaning and handles
   paraphrase; BM25 matches exact words and nails rare proper nouns. They fail in
   opposite ways, so running both and combining them beats either alone.

2. **Reciprocal Rank Fusion.** The two result lists use incomparable score
   scales (cosine similarity vs BM25 score), so they are merged by *rank*
   instead: `score(d) = Σ 1 / (k + rank(d))` with `k = 60`. A passage ranked
   highly by either method floats up; one ranked highly by both wins.

3. **Cross-encoder reranking.** First-pass retrieval uses fast bi-encoder
   vectors, which embed the query and the chunk separately. A cross-encoder
   instead reads the (query, chunk) pair *together* and scores true relevance —
   slower, so it is only run on the fused shortlist, but far more accurate for
   picking the final handful.

4. **Parent expansion.** We matched on small child chunks for precision, but the
   language model receives each child's larger parent span so it has enough
   surrounding context to answer well.

The selected passages are then handed to Claude as citable `document` blocks with
native citations enabled, so every sentence in the answer can be traced back to a
specific chapter and page. The page shown is the page of the quoted words, not
the whole passage's range: each parent records where each of its pages begins,
so the character range Claude returns for a quote maps to an exact page. See [ADR-0004](./adr/0004-hybrid-search-rrf-rerank.md)
and [ADR-0005](./adr/0005-grounded-answers-native-citations.md).

---

## 6. Key cross-cutting decisions

- **Multi-document isolation.** Each book gets its own Chroma collection
  (`doc_<id>`) and its own chunk file, so books never bleed into each other's
  answers and one can be deleted cleanly.
- **Background indexing with a registry.** A JSON registry tracks every book and
  its status; indexing runs off the request thread. If the server restarts
  mid-index, the next startup marks that job as failed (so the UI stops
  waiting); it is not resumed, and the book has to be uploaded again.
- **Pluggable voice.** Text-to-speech sits behind a small interface so the voice
  provider can be swapped without touching the pipeline.
- **Concurrency safety.** The registry is guarded by a lock and written
  atomically (temp file + rename) so concurrent uploads cannot corrupt it.
