"""Are the answers right, and would sending Claude the whole book do better?

    python -m eval.run_eval

Claude Opus answers every question in qa_set.json through the app's own search
and answerer. A different model, Claude Sonnet, marks each answer against the
reference answer. Questions the book does not cover should be declined. Ten of
the questions are also answered from a whole book, with no search.

Answers and verdicts are kept in .cache/, so only the first run costs money.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from statistics import median

import anthropic
from anthropic.resources.messages import Messages
from pypdf import PdfReader

from app import answerer, config, library
from app.retriever import RetrievedPassage, Retriever
from eval.shared import EVAL_DIR, Cache, load_questions, load_retrievers

JUDGE_MODEL = "claude-sonnet-5-6"
CONCURRENCY = 5
# One book, and every third question on it so that nobody picks which. Sending
# a book costs over a dollar the first time and a few cents once it is cached.
WHOLE_BOOK = "python"
WHOLE_BOOK_STEP = 3

# US dollars per million tokens: input, cache write, cache read, output.
# https://platform.claude.com/docs/en/about-claude/pricing (read 2027-01-01)
PRICES = {
    config.ANSWER_MODEL: (4.00, 5.00, 0.20, 20.00),
    JUDGE_MODEL: (2.00, 2.50, 0.10, 10.00),
}

_JUDGE_PROMPT = """\
Mark a study assistant's answer to a question about a book.

Question: {question}
Reference answer: {reference}
Assistant's answer: {answer}

The answer is correct if it gives the key facts of the reference answer, in any
words. Extra detail is fine unless it contradicts the reference. It is wrong if
a key fact is missing or contradicted, or if it says the book does not cover
the question. Give your reason in one sentence, then the verdict."""

_JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"reason": {"type": "string"}, "correct": {"type": "boolean"}},
    "required": ["reason", "correct"],
    "additionalProperties": False,
}


# generate_answer() does not return its token usage, so note it on the way past.
_create = Messages.create
_last = threading.local()


def _create_and_note_usage(self, **kwargs):
    content = kwargs["messages"][0]["content"]
    if len(content) > config.FINAL_TOP_K + 1:  # a whole book: cache all but the question
        content[-2]["cache_control"] = {"type": "ephemeral"}
    response = _create(self, **kwargs)
    _last.usage = response.usage
    return response


Messages.create = _create_and_note_usage


def cost(model: str, usage: dict, *, as_if_uncached: bool = False) -> float:
    """What a call cost in dollars, or would have cost with nothing cached."""
    fresh, write, read, output = PRICES[model]
    if as_if_uncached:
        write = read = fresh
    return (usage["input"] * fresh + usage["cache_write"] * write
            + usage["cache_read"] * read + usage["output"] * output) / 1e6


def answer(question: str, passages: list[RetrievedPassage], cache: Cache) -> dict:
    """The app's answer with its citations, time taken and token usage."""
    def ask() -> dict:
        start = time.perf_counter()
        result = answerer.generate_answer(question, passages)
        seconds = time.perf_counter() - start
        usage = _last.usage
        return {**asdict(result), "seconds": seconds, "usage": {
            "input": usage.input_tokens, "output": usage.output_tokens,
            "cache_write": usage.cache_creation_input_tokens or 0,
            "cache_read": usage.cache_read_input_tokens or 0}}

    key = [config.ANSWER_MODEL, answerer._SYSTEM, question, *(p.text for p in passages)]
    return cache.get_or_make("\n".join(key), ask)


def judge(item: dict, answer_text: str, cache: Cache) -> dict:
    """Sonnet's verdict on one answer, with its reason."""
    prompt = _JUDGE_PROMPT.format(
        question=item["question"], reference=item["answer"], answer=answer_text)

    def ask() -> dict:
        client = anthropic.Anthropic(api_key=config.require_anthropic_key(), max_retries=5)
        response = client.messages.create(
            model=JUDGE_MODEL,
            max_tokens=4096,  # its thinking counts towards this
            messages=[{"role": "user", "content": [{"type": "text", "text": prompt}]}],
            output_config={"format": {"type": "json_schema", "schema": _JUDGE_SCHEMA}},
        )
        verdict = json.loads(next(b.text for b in response.content if b.type == "text"))
        return {**verdict, "usage": {
            "input": response.usage.input_tokens, "output": response.usage.output_tokens,
            "cache_write": 0, "cache_read": 0}}

    return cache.get_or_make(JUDGE_MODEL + prompt, ask)


def quote_is_on_its_pages(citation: dict, page_texts: list[str]) -> bool:
    """Whether the PDF has the quote on the page cited, or split across the two."""
    def squash(text: str) -> str:
        return "".join(text.split())

    quote = squash(citation["quoted_text"])
    first = squash(page_texts[citation["start_page"]])
    last = squash(page_texts[citation["end_page"]])
    return any(quote[:i] in first and quote[i:] in last for i in range(len(quote) + 1))


def whole_book(retriever: Retriever) -> list[RetrievedPassage]:
    """Every passage of a book in order, in place of the five search would pick."""
    return [RetrievedPassage(
        parent_id=p.id, chapter_number=p.chapter_number, chapter_title=p.chapter_title,
        start_page=p.start_page, end_page=p.end_page, text=p.text,
        page_breaks=p.page_breaks) for p in retriever.parents.values()]


def evaluate(items: list[dict], passages: Iterable[list[RetrievedPassage]],
             pages: dict[str, list[str]], *, warm_up: bool = False) -> list[dict]:
    """Answer and mark each question, a few at a time.

    Leaves out, and names, any that Claude could not be asked about.
    """
    answers, verdicts = Cache("answers"), Cache("verdicts")
    unfinished = {}

    def one(item: dict, found: list[RetrievedPassage]) -> dict | None:
        try:
            return mark(item, found)
        except anthropic.APIError as e:
            unfinished[item["id"]] = str(e)
            return None

    def mark(item: dict, found: list[RetrievedPassage]) -> dict:
        result = answer(item["question"], found, answers)
        row = {**item, "expected": item["answer"], "answer": result,
               "sent": [p.parent_id for p in found[:config.FINAL_TOP_K]],
               "good_citations": sum(quote_is_on_its_pages(c, pages[item["book"]])
                                     for c in result["citations"])}
        if item["passages"]:
            row["verdict"] = judge(item, result["text"], verdicts)
        return row

    jobs = list(zip(items, passages))
    first = [one(*jobs.pop(0))] if warm_up else []  # so the rest can read the cached book
    with ThreadPoolExecutor(max_workers=CONCURRENCY) as pool:
        rows = first + list(pool.map(lambda job: one(*job), jobs))
    if unfinished:
        print(f"\nNot finished: {' '.join(sorted(unfinished))}\n  {next(iter(unfinished.values()))}")
    return [row for row in rows if row]


def run() -> None:
    books, questions = load_questions()
    retrievers = load_retrievers(books)
    pages = {name: [page.extract_text() for page in PdfReader(
        library._doc_dir(book["document_id"]) / "source.pdf").pages]
        for name, book in books.items()}

    found, search_seconds = [], []
    for q in questions:
        start = time.perf_counter()
        found.append(retrievers[q["book"]].retrieve(q["question"]))
        search_seconds.append(time.perf_counter() - start)
    rows = evaluate(questions, found, pages)

    sample = [q for q in questions if q["book"] == WHOLE_BOOK][::WHOLE_BOOK_STEP]
    book = whole_book(retrievers[WHOLE_BOOK])
    book_rows = evaluate(sample, [book] * len(sample), pages, warm_up=True)

    (EVAL_DIR / "results_answers.json").write_text(json.dumps(
        {"search": rows, "whole_book": book_rows}, indent=1, ensure_ascii=False))

    print_summary("With search, all questions", rows)
    print(f"  search took {median(search_seconds):.2f} s (median, without embedding the question)")
    ids = {q["id"] for q in sample}
    print_summary("With search, the whole-book questions", [r for r in rows if r["id"] in ids])
    print_summary(f"Whole {WHOLE_BOOK} book, no search", book_rows)
    judged = [r["verdict"]["usage"] for r in rows + book_rows if "verdict" in r]
    print(f"\nMarking cost ${sum(cost(JUDGE_MODEL, u) for u in judged):.2f}")
    print_mistakes(rows + book_rows)


def print_summary(title: str, rows: list[dict]) -> None:
    print(f"\n{title}: {len(rows)} finished")
    if not rows:
        return
    covered = [r for r in rows if r["passages"]]
    uncovered = [r for r in rows if not r["passages"]]
    citations = sum(len(r["answer"]["citations"]) for r in rows)
    usages = [r["answer"]["usage"] for r in rows]
    for book in sorted({r["book"] for r in covered}):
        mine = [r for r in covered if r["book"] == book]
        print(f"  {book}: {sum(r['verdict']['correct'] for r in mine)} of {len(mine)} correct")
    print(f"  declined {sum(r['answer']['out_of_scope'] for r in uncovered)} of {len(uncovered)} "
          f"uncovered questions, and {sum(r['answer']['out_of_scope'] for r in covered)} "
          f"of {len(covered)} covered ones")
    print(f"  {sum(r['good_citations'] for r in rows)} of {citations} quotes on the page cited")
    print(f"  {median(r['answer']['seconds'] for r in rows):.1f} s to answer (median), "
          f"{max(r['answer']['seconds'] for r in rows):.1f} s slowest")
    print(f"  ${median(cost(config.ANSWER_MODEL, u) for u in usages):.3f} an answer (median), "
          f"${median(cost(config.ANSWER_MODEL, u, as_if_uncached=True) for u in usages):.3f} "
          f"if nothing were cached, ${sum(cost(config.ANSWER_MODEL, u) for u in usages):.2f} in all")


def print_mistakes(rows: list[dict]) -> None:
    print("\nWrong, or not declined when it should have been:")
    for r in rows:
        if "verdict" in r and not r["verdict"]["correct"]:
            print(f"  {r['id']} {r['question']}\n      {r['verdict']['reason']}")
        elif "verdict" not in r and not r["answer"]["out_of_scope"]:
            print(f"  {r['id']} {r['question']}\n      {r['answer']['text'][:300]}")


if __name__ == "__main__":
    run()
