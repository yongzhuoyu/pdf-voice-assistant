# 0013 — Rewrite follow-up questions before searching

**Status:** Accepted
**Date:** 2027-01-01

## Context

Every question was handled alone. After "What is a list in Python?", the natural
next question is "What about tuples?", and that fails at the search: keyword
search has one useful word, and meaning search gets a sentence with no subject.
The right passages are never found, so the answer cannot be right either.

## Decision

The client sends recent turns (`question` and `answer`) as `history`. Before the
search, Claude Haiku (`config.CONTEXT_MODEL`) rewrites the question so that it
makes sense alone: "What about tuples?" becomes, for example, "What is a tuple
in Python?". Both the search and Opus then get only the rewritten question.

- **No history, no call.** A first question costs nothing extra.
- **A question that already makes sense is kept.** Haiku is told to repeat it
  exactly. If only capitals or punctuation changed, the original is used.
- **A failed rewrite never blocks a question.** If it fails, is cut short, comes back empty or
  takes longer than 5 seconds, the original question is used.
- **The reader sees it.** The reply carries `searched_for` when the question was
  changed, so a wrong rewrite is visible.
- **History is never a source.** Opus does not see it, so it cannot cite or
  repeat an earlier answer as if it came from the book.
- **Three turns, 1,500 characters of each question and answer.** Follow-ups
  nearly always refer to something recent. Longer text is cut: the rewrite needs
  the topic, not every detail.

## Alternatives rejected

- **Give Opus the whole conversation.** It would understand the question, but
  the search runs first and would still look for "What about tuples?". Earlier
  answers would also sit beside the passages as a second, uncited source.
- **Join the previous question to the new one.** No extra call, but the search
  then mixes both topics, which is worst when the reader changes subject.
- **Let Opus call the search as a tool.** It could phrase its own searches, but
  every question would take at least one more round trip to the slowest model.
- **Keep the conversation on the server.** That needs sessions and storage. The
  client already has the turns on screen.

## Consequences

- A follow-up question makes one more small call before the search: 0.6 s on
  median, 1.0 s at most, over eight questions.
- All eight were handled correctly (2027-01-01): six follow-ups were rewritten as
  intended, and two questions that already made sense were kept. Eight is a
  sanity check, not a rate.
- Haiku can misread the history or change a question that was fine. Nothing
  checks for that; `searched_for` lets the reader notice.
- "Say that more simply" becomes a fresh question about the same topic. Opus
  cannot shorten its last answer, because it does not see it.
- Both question routes, `/ask/stream` and `/voice/stream`, take the history.
