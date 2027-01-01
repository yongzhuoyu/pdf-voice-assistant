# Testing strategy

Passing unit tests show that the code does what we meant. They don't show that
the answers are good or that the grading is fair. So there are three layers:

| Layer | Question it answers | Where | Cost |
|---|---|---|---|
| **Automated tests** | Does the code do what we meant, including when a service fails? | `backend/tests/`, `frontend/src/**/*.test.*` | Free, seconds |
| **Evaluations** | Is the right passage found? Are answers right? Is grading fair? | `backend/eval/` | Gemini quota, Claude credit |
| **Full run** | Does it all work together in a real browser? | By hand, checklist below | A few cents |

---

## 1. Automated tests

```bash
cd backend && source .venv/bin/activate && python -m pytest -q   # 142 tests, about 10 s
cd frontend && npm test && npm run lint && npm run build         # 47 tests
```

They need no network and no API keys. Claude, Gemini and Deepgram are replaced
with stubs, and `backend/tests/conftest.py` builds small PDFs whose sentences
name their own chapter and page, so every test knows the right answer.

| Backend file | What it protects |
|---|---|
| `test_parser.py` | Chapters from the outline, headings or page blocks; repeated headers and footers removed; a scan is rejected with a reason. |
| `test_chunker.py` | Every chunk names the page its text is on, belongs to a real parent and respects the size limit. |
| `test_contextualizer.py` | Each chapter is cached before its other passages are sent; only passages without a sentence are paid for. |
| `test_embedder.py` | Batches fit the free tier and keep their order; an index is searched with the model that built it; readable errors. |
| `test_search.py`, `test_retriever.py` | Keyword search ignores passages sharing no word; the reranker can reorder but not drop the top meaning match; one parent appears once. |
| `test_answerer.py` | A quote cites the page it is on, including across a page break; a refused question still gets a reply. |
| `test_streaming.py` | The scope tag never shows; speech starts before the answer ends and stays in order; failures at each point; hanging up stops the work. |
| `test_followup.py` | Only recent history is sent; a failed rewrite falls back to the original question. |
| `test_grading.py`, `test_grading_eval.py` | The verdict rule; made-up quotes are dropped; instructions inside an answer stay out of the prompt. |
| `test_practise.py` | Hint, retry, reveal; review dates; a failed call doesn't use up the retry; the learner's override. |
| `test_library.py` | One book indexed at a time; finished context sentences survive a failure. |
| `test_api.py`, `test_voice.py` | One slow request doesn't block the others; bad uploads; speech failure keeps the text; Deepgram's length limit. |

The frontend tests use [Vitest](https://vitest.dev/) and
[Testing Library](https://testing-library.com/docs/react-testing-library/intro/).
They click and type as a reader would, and concentrate on timing: an answer that
arrives after the book or mode changed must not appear, a sentence must not play
over the microphone, and the passage must not show before the final verdict.

---

## 2. Evaluations

Results below are from 2027-01-01, on *Pro Git* and *Introduction to Python
Programming*, both indexed with Gemini.

### Is the right passage found?

```bash
python -m eval.run_retrieval                  # 52 questions the books answer
python -m eval.run_retrieval fresh_set.json   # 32 more, written to check ADR 0014
```

Each question is labelled with the passages that answer it. It counts as found
if one of them is among the five passages sent to Claude.

| | 52 questions | 32 new questions |
|---|---|---|
| Found | 52 | 32 |
| Found and ranked first | 41 | 22 |

The script also runs each stage on its own. That showed the reranker was making
the order worse, which led to [ADR-0014](./adr/0014-fuse-reranker-with-dense.md).
The 52 questions helped choose that change, so the 32 are the fairer check.

### Are the answers right?

```bash
python -m eval.run_eval      # costs Claude credit the first time, then cached
```

Claude Opus answers through the app's own search. A different model, Claude
Sonnet, marks each answer against a written reference, so the writer does not
mark its own work.

**Partly run: 42 of 60 questions**, before the search change in ADR-0014 and
before Claude was told to write commands exactly as the book does.

| | Result |
|---|---|
| Correct, when the book covers the question | 36 of 38 |
| Declined, when it does not (Python book only) | 4 of 4 |
| Quotes found on the page they cite | 202 of 202 |
| Median time to answer | 3.6 s |
| Cost per answer | about $0.07 |

Not run yet: 18 of the *Pro Git* questions, and the comparison with sending
Claude the whole book instead of searching.

### Is the grading fair?

```bash
python -m eval.run_grading_eval
```

35 labelled answers to eight questions: paraphrases that must pass, and
confident wrong, swapped or partial answers that must not.

| | Result |
|---|---|
| Wrong or partial answer marked correct | 0 of 23 |
| Correct answer marked wrong or partial | 0 of 12 |
| Exact verdict | 35 of 35 |

### How far to trust these numbers

- One author wrote the questions, the labels and the reference answers. Real
  learners ask messier questions.
- The sets are small: 52 of 52 does not mean search never fails.
- Both books are technical English.
- An earlier evaluation scored 100% on everything and was removed. Its book had
  about 12 passages, so returning five found the right one by luck 42% of the
  time, and the model that wrote the answers also marked them.

---

## 3. Full run in a browser

Start both servers and go through this after any change to the API or frontend:

| Do | Expect |
|---|---|
| Type a question | Text appears as it is written; sources show chapter, page and quote |
| Ask a follow-up ("When should I not do it?") | "Searched for…" shows the full question |
| Ask by voice | Your words appear first, then the answer, read aloud sentence by sentence |
| Press Stop, then Replay | The voice stops and the text still arrives; Replay reads it all |
| Ask something the book doesn't cover | It says so, with no sources |
| Practise: give a wrong answer, twice | A hint; then the verdict, key points, passage and page |
| "I think I was right" | The answer counts as correct |
| Switch book while an answer arrives | Nothing from the old one appears or plays |
| Switch mode while an answer arrives | The voice stops; the answer is there when you switch back |
| Ask again before an answer has finished | The unfinished answer stays under "Earlier", and a follow-up can refer to it |
| Add a book and keep asking | Your answer stays; a notice offers the new book when it is ready |
| Open the page before the backend is running | It says so, then connects by itself |

Last run on 2027-01-01 in Chromium with the real services, including a 10-page
upload and killing the backend in the middle of an answer. The microphone was fed
a recorded voice. In WebKit, the engine Safari uses, only typed questions and
spoken Practise questions were run. Before a demo, check a real microphone on the
presenting laptop. **Not tested:** Safari itself, Firefox, and uploading a full
book since these changes.
