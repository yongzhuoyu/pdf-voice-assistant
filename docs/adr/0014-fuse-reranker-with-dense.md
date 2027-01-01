# 0014 — Combine the reranker's order with the meaning search's

**Status:** Accepted (changes the last step of [0004](./0004-hybrid-search-rrf-rerank.md))
**Date:** 2027-01-01

## Context

In 0004 the cross-encoder had the final say: whatever order it gave the fused
candidates was the order used. 0004 said this "measurably improves the final
ordering", but the evaluation behind that claim was too easy to show it.

The first evaluation on the two sample books (52 questions, each labelled with
the passages that answer it) showed the opposite. Meaning search alone put the
right passage first more often than the whole pipeline did. The reranker is a
small, general web-search model; the Gemini embeddings are stronger, and it was
overruling them. "What does git status -s show?" is an example: meaning search
found the right passage, and the reranker pushed it out of the top five.

## Decision

Fuse the reranker's order with the meaning search's order, using the same
Reciprocal Rank Fusion as the first step. The reranker can move a passage, but
one that meaning search ranks highly is no longer lost on its word alone.

## How it was checked

The idea came from looking at the 52 questions, so a gain on those proves
little. We drew 32 unused passages at random, wrote one question for each, and
fixed the rule before running anything: adopt the change only if the right
passage ranks higher more often than lower, and no fewer are found.

| | 52 questions: in top 5 | first | MRR | 32 new: in top 5 | first | MRR |
|---|---|---|---|---|---|---|
| Keyword search only | 37 | 21 | 0.51 | 20 | 13 | 0.50 |
| Meaning search only | 50 | 47 | 0.93 | 32 | 24 | 0.85 |
| Before: reranker decides | 50 | 33 | 0.76 | 29 | 18 | 0.70 |
| **Now: reranker and meaning search fused** | **52** | 41 | 0.87 | **32** | 22 | 0.81 |

MRR is the average of 1 / (position of the right passage), so 1.0 means always
first. On the new questions the right passage moved up for 11 and down for 2
(sign test, p = 0.02).

`python -m eval.run_retrieval` and `python -m eval.run_retrieval fresh_set.json`
print these tables.

## Alternatives considered

- **Meaning search only.** It is simpler and puts the right passage first more
  often, but it missed 2 of the 84 questions, and the full pipeline missed none.
  Claude reads all five passages, so being among them matters more than being
  first. Two questions is thin evidence, though: on these books the keyword
  search and the reranker are an inexpensive safety net, not the main source of
  quality.
- **Give the reranker the context sentence too.** It fixed two of the 52
  questions and broke two others.
- **A larger reranker.** Not tried. It would be slower on a laptop, and nothing
  is missed on these questions now.

## Consequences

- The reranker's scores no longer leave `retriever.py`; only the order does.
- The questions were written by one author from passages they had just read, and
  each new question has one passage labelled even if another also answers it.
  They are good for comparing designs, less so as an absolute score.
- Both books are technical English. Other material could favour other weights.
