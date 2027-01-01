# 0007 — Practise mode follows evidence from learning research

**Status:** Accepted; grading rules are in [0011](./0011-grading-practise-answers.md)
**Date:** 2026-12-28

## Context

Ask mode answers questions. On its own that is the study habit research rates
least useful: reading an answer is close to rereading. The point of a study
partner is to make the learner *retrieve* the material, then check them against
the source.

Two findings shape the risk. An AI that hands out answers can make students
feel they are learning while they learn less: in a field experiment with about
1,000 high-school students, plain GPT-4 raised practice scores by 48% but left
students 17% worse on the later exam without it; a version that gave hints
instead of answers raised practice scores by 127% with no exam penalty
(Bastani et al., PNAS 2025). Conversely, an AI tutor that is anchored to
correct material, so that it cannot hallucinate, out-performed in-class active
learning in a Harvard physics trial (Kestin et al., Scientific Reports 2025).
Practise mode should be the second kind: it makes you think, and it is anchored
to your own document through citations.

## Decision

Practise mode follows six principles, each tied to a finding.

| # | Principle | Evidence |
|---|---|---|
| 1 | **Ask before telling.** The passage stays hidden until the learner has answered. | Practice testing is one of only two techniques rated "high utility" of ten reviewed (Dunlosky et al., 2013); testing beats restudying on retention after 2 days and 1 week, though not after 5 minutes (Roediger & Karpicke, 2006). |
| 2 | **Immediate feedback with the exact passage**, so the learner can check the grader as well as the answer. | Feedback strengthens the testing effect (Roediger & Butler, 2011). The passage is also the guard against the grader hallucinating. |
| 3 | **A hint before the answer.** A wrong answer gets one hint drawn from the passage and one retry, then the answer is revealed. | Students learned as well when tutors only prompted them (Chi et al., 2001); hint-giving, not answer-giving, avoided the harm in Bastani et al. |
| 4 | **Weak spots come back later, spaced.** Missed passages are re-tested in a later session, with gaps that grow as the learner gets them right (a Leitner-style box schedule). | Spaced practice is the other "high utility" technique; the best gap grows with how long the material must be remembered (Cepeda et al., 2006). |
| 5 | **Same passage, new question.** A re-test asks a freshly generated question about the same passage, not the identical question. | Repeating a question invites memorising the question-answer pair; testing also improves performance on *new* inference questions (Butler, 2010 — one replication, so treat as suggestive). |
| 6 | **Ask how sure the learner is.** A confident wrong answer is flagged and given the clearest feedback. | High-confidence errors are *more* likely to be corrected after feedback than low-confidence ones — the hypercorrection effect (Butterfield & Metcalfe, 2001). |

**Weak-spots registry.** Results are recorded **per passage** (the child chunk
id), not per question text, together with the learner's confidence, the verdict
and the box the passage is in. That is what makes principle 5 possible: any
number of different questions can be generated for one passage, and the
schedule tracks the passage. It is stored as JSON alongside the existing
document registry; no database is added unless a real query needs one.
*(Update, 2027-01-01: only what the schedule uses is kept: the box, the due date,
whether the learner was sure of a wrong answer, and the questions already asked.)*

## Consequences

- Practise is a study tool with a defensible design, not a quiz bolted on: every
  behaviour above can be traced to a published finding.
- Principle 3 and 5 cost extra model calls (a hint, a fresh question). Questions
  can be generated ahead of time per chapter to keep the conversation quick.
- Principle 6 adds one step to every answer. It must be quick by voice ("sure" /
  "not sure") or it will be skipped.
- **Still open:** how to grade fairly — what form the reference answer takes so
  a paraphrase can match it; whether the grader sees only the source passage or
  also retrieves using the learner's answer; and whether a false fail or a false
  pass is worse. Those rules will get their own record once designed and
  measured against a labelled set of learner answers.

## References

- Dunlosky, Rawson, Marsh, Nathan & Willingham (2013). Improving students' learning with effective learning techniques. *Psychological Science in the Public Interest* 14(1), 4–58.
- Roediger & Karpicke (2006). Test-enhanced learning. *Psychological Science* 17(3), 249–255.
- Roediger & Butler (2011). The critical role of retrieval practice in long-term retention. *Trends in Cognitive Sciences* 15(1), 20–27.
- Cepeda, Pashler, Vul, Wixted & Rohrer (2006). Distributed practice in verbal recall tasks. *Psychological Bulletin* 132(3), 354–380.
- Butler (2010). Repeated testing produces superior transfer of learning relative to repeated studying. *JEP: Learning, Memory, and Cognition* 36, 1118–1133.
- Butterfield & Metcalfe (2001). Errors committed with high confidence are hypercorrected. *JEP: Learning, Memory, and Cognition*.
- Chi, Siler, Jeong, Yamauchi & Hausmann (2001). Learning from human tutoring. *Cognitive Science* 25.
- VanLehn (2011). The relative effectiveness of human tutoring, intelligent tutoring systems, and other tutoring systems. *Educational Psychologist* 46(4).
- Bastani et al. (2025). Generative AI without guardrails can harm learning. *PNAS* 122(26).
- Kestin, Miller, Klales, Milbourne & Ponti (2025). AI tutoring outperforms in-class active learning. *Scientific Reports* 15, 17458.
