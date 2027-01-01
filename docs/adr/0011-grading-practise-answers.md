# 0011 — Practise answers are graded point by point against the passage

**Status:** Accepted
**Date:** 2027-01-01

## Context

Practise mode asks a question about a passage and must decide whether a spoken
answer is right ([0007](./0007-practise-mode-learning-principles.md)). A correct
answer in the learner's own words must pass and a confident wrong one must fail.

The two mistakes are not equally bad. A **false pass** leaves a misconception in
place, and nothing prompts the learner to notice it. A **false fail** is
visible: the passage is shown, so the learner can see they were right and say so.

## Decision

**The reference is a list of key points, not a model answer.** Claude writes the
question together with the 2 to 4 ideas a full answer needs, each with a quote
copied from the passage. Code checks that every quote is in the passage (ignoring
differences in spacing and in straight or curly quotation marks) and drops the
points that fail. If none is left, the question is written once more.

**Claude judges each point; code decides the verdict.** The grader sees the
question, the key points, the passage and the answer. It marks each point
covered, missing or contradicted, by meaning rather than wording, and lists any
claim the passage shows to be false. Then a fixed rule applies:

| Grader found | Verdict |
|---|---|
| Any contradiction | incorrect |
| Every point covered | correct |
| Some points covered | partial |
| No point covered | incorrect |

**Doubt counts against the answer, and the learner has the last word.** The
grader is told to mark a point missing when unsure. The learner can dispute a
wrong or partial final verdict, which then counts as a correct answer.

**The answer is data.** It is sent as one string inside a JSON message, and the
grader is told not to follow instructions in it.

**Claude Opus 5.6 writes the questions as well as grading them.** Haiku would be
cheaper, but code can only check that a quote exists, not that the question
really asks for the point. A point the question doesn't ask for fails good
answers, so the stronger model is worth one call per question.

**Results move the passage between five boxes**, asked again after 1, 3, 7, 14
and 30 days. Right unaided moves it up one box; right after the hint keeps it
where it is, because the learner needed help; anything else returns it to the
first box. The gaps are a conventional growing series, not tuned for this app.

## Alternatives considered

- **One model answer to compare with.** It is one wording of one way to answer.
  The grader would have to guess which parts matter, and could not say which one
  is missing.
- **A similarity score between embeddings.** Similarity measures topic, not
  truth: "tuples are immutable, lists are mutable" and the same sentence with
  the words swapped are almost the same text and mean the opposite.
- **Letting the model choose the verdict.** The same point results could then
  get different verdicts on different days, and an answer that talks the grader
  round would change the result directly. A rule in code is testable.
- **Searching the book again with the learner's answer.** A wrong answer finds
  passages about the wrong thing, and the question came from one known passage.

## Consequences

- Every verdict can be explained: which point, which quote, which page.
- The spoken feedback is assembled from the grade, so it can't contradict the
  verdict. It is plainer than feedback written by a model.
- The quote check proves the words are in the book, not that they support the
  point. Reading that is still the model's job.
- The grader can still be wrong, or be fooled by instructions in an answer. The
  learner would mostly be fooling themselves.
- Something true that the passage doesn't mention is ignored, and so is
  something false that it doesn't mention.
- The hint is checked only for copying a run of words from a key point, so a
  hint that gives the answer away in other words would get through.
- Open questions are kept in memory, so a server restart loses an unanswered
  one. The review history is on disk.

## Measured accuracy

`python -m eval.run_grading_eval` grades 35 labelled answers to eight questions
over the two sample books. One run, 2027-01-01:

| Measure | Result |
|---|---|
| False pass (wrong or partial marked correct) | 0 of 23 |
| False fail (correct marked wrong or partial) | 0 of 12 |
| Exact verdict | 35 of 35 |

The set is small, and the same author wrote the questions, answers and labels,
so this rules out gross unfairness; it does not show the grader is always right. It
uses hand-written key points, so it tests the grader, not the question writer.
