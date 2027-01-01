# 0009 — Gemini embeddings, with the local model as a switch

**Status:** Accepted (replaces the embedding choice in [0006](./0006-deepgram-voice-chroma-store.md))
**Date:** 2026-12-30

## Context

Meaning search compares the vector of a question with the vector of each
passage. We used Chroma's bundled model, `all-MiniLM-L6-v2`, because it is free
and needs no key. It reads at most 256 word-pieces and silently ignores the
rest, while a passage plus its context sentence is about 350–400. So the end of
most passages could not be found by meaning at all; only keyword search saw it.

## Options

- **Smaller passages** that fit in 256 word-pieces. Free, but it lets a model's
  limit decide how the book is cut.
- **A local model with a longer input.** No key and nothing leaves the machine,
  but slower on a laptop and one more large download.
- **A hosted model.** Anthropic has no embedding model of its own; its
  [Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval)
  experiments found Gemini and Voyage embeddings the most effective.

## Decision

Use Google's [`gemini-embedding-001`](https://aistudio.google.com/docs/embeddings),
which reads up to 2,048 tokens. It takes a *task type*, so passages and
questions are embedded differently (`RETRIEVAL_DOCUMENT`, `RETRIEVAL_QUERY`).
The newer `gemini-embedding-2` adds images, audio and a longer input, none of
which we need.

`config.EMBED_MODEL` switches back to the local model. Vectors from different
models cannot be compared, so each index records the model that built it and is
always searched with that one.

## Consequences

- Whole passages are searchable by meaning. Searching for 60 passages of the
  OpenStax book by their own last 25 words, the right one came first 20 times
  (4 with the local model) and in the top five 51 times (26). This checks the
  truncation problem only. *(Added 2027-01-01: on 84 real questions, meaning
  search found the right passage in its top five 82 times with Gemini and 76 with
  the local model, and put it first 71 times against 51. The effect on the
  answers themselves is not measured.)*
- A third provider and key. Every question now makes one more network call, and
  search fails if Gemini is unreachable.
- Passages and questions are sent to Google. On the free tier Google may use
  them to improve its products; on the paid tier it does not
  ([pricing](https://aistudio.google.com/docs/pricing)).
- The free tier allows 30,000 tokens a minute, so passages go out in batches of
  25 and wait for the limit; the OpenStax book takes about 5½ minutes. Books
  are indexed one at a time because they share that limit.
- It also allows only 1,000 texts a day, counting every passage and question.
  Our two sample books have 443 and 737 passages, so they need two days, or
  the paid tier. If the limit stops a book, adding the same PDF again continues
  from the saved context sentences instead of paying Claude twice.
- Paid use is cheap: at $0.15 per million tokens, a 400-page book is a few cents.
- The key is checked before indexing starts, so a missing one fails before any
  paid Claude calls. `scripts/reembed.py` converts existing books using their
  saved context sentences, again without Claude calls.
