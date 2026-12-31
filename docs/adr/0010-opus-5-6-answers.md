# 0010 — Claude Opus 5.6 for answers

**Status:** Accepted
**Date:** 2026-12-31

## Context

Answers were written by Claude Opus 4.8 ([0005](./0005-grounded-answers-native-citations.md)).
Opus 5.6 came out on 21 December 2026, costs less ($4 / $20 per million input /
output tokens, against $5 / $25), and is the model Anthropic
[suggests starting with](https://platform.claude.com/docs/en/about-claude/models/overview).
Its thinking can't be turned off, which could have made spoken answers slower.

Both models answered the same 18 questions over the two sample books (14 the
books cover, 4 they don't), each given identical retrieved passages:

| | Opus 4.8 | Opus 5.6, low effort | Opus 5.6, medium effort |
|---|---|---|---|
| Median time | 5.6 s | 3.9 s | 4.1 s |
| Slowest | 9.5 s | 5.4 s | 5.4 s |
| Quotes found on the cited page | 73 of 73 | 86 of 86 | 85 of 85 |
| Average answer | 184 words | 118 words | 119 words |

Both models answered 13 of the 14 covered questions correctly. Both missed the
same one ("What does git status -s show?") because search did not find the
right passage, and both said so rather than guessing.

## Decision

Use Opus 5.6 at its default effort, medium. Low effort was no better on these
questions, and the default needs no extra setting.

Thinking counts towards `max_tokens`, so the limit rises from 1,024 to 4,096.
Opus 5.6 can decline a question with no text at all, so a refusal now returns a
fixed sentence instead of an empty answer.

## Consequences

- Answers arrive sooner, are shorter to listen to, and cost less.
- The test is small: one run, with correctness read by eye rather than scored.
  The evaluation set still to be written should repeat the comparison.
- Claude Fable 5.2 is more capable but costs twice as much; nothing in these
  questions needed it.
