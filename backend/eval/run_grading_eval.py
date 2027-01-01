"""Measures how fairly Practise mode grades, on hand-labelled answers.

    cd backend && python -m eval.run_grading_eval

Makes one Claude call per case in grading_set.json. Two rates matter most:
false pass (a wrong or partial answer marked correct) and false fail (a correct
answer marked wrong or partial).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.grading import DraftPoint, Grade, PractiseError, Question, check_quotes, grade_answer

SET_PATH = Path(__file__).resolve().parent / "grading_set.json"
CONCURRENCY = 8


def load_cases() -> list[dict]:
    """One flat case per learner answer, each with its question and passage."""
    data = json.loads(SET_PATH.read_text(encoding="utf-8"))
    cases = []
    for item in data["passages"]:
        points = check_quotes([DraftPoint(**p) for p in item["key_points"]], item["passage"])
        question = Question(text=item["question"], points=points)
        for case in item["cases"]:
            cases.append({**case, "question": question, "passage": item["passage"]})
    return cases


def run(cases: list[dict], grade: Callable[[Question, str, str], Grade] = grade_answer
        ) -> list[dict]:
    """Grade every case in parallel and add what the grader said to each."""
    def run_one(case: dict) -> dict:
        try:
            result = grade(case["question"], case["passage"], case["answer"])
        except PractiseError as e:  # one refusal shouldn't lose the other results
            return {**case, "got": "error", "detail": e.message}
        return {**case, "got": result.verdict,
                "detail": f"points={result.statuses} hint={result.hint!r}"}

    with ThreadPoolExecutor(max_workers=CONCURRENCY) as pool:
        return list(pool.map(run_one, cases))


def summarise(rows: list[dict]) -> dict[str, tuple[int, int]]:
    """Each measure as (count, out of); cases that got no grade are only in errors."""
    graded = [r for r in rows if r["got"] != "error"]
    should_pass = [r for r in graded if r["expected"] == "correct"]
    should_not = [r for r in graded if r["expected"] != "correct"]
    return {
        "false pass": (sum(r["got"] == "correct" for r in should_not), len(should_not)),
        "false fail": (sum(r["got"] != "correct" for r in should_pass), len(should_pass)),
        "exact verdict": (sum(r["got"] == r["expected"] for r in graded), len(graded)),
        "errors": (len(rows) - len(graded), len(rows)),
    }


def main() -> None:
    rows = run(load_cases())
    for r in rows:
        mark = "ok   " if r["got"] == r["expected"] else "WRONG"
        print(f"{mark} {r['id']:<12} {r['kind']:<16} expected={r['expected']:<10} got={r['got']}")
        if r["got"] != "correct":  # shown so a person can check the hint gives nothing away
            print(f"      {r['detail']}")
    print()
    for name, (count, total) in summarise(rows).items():
        print(f"{name:<14} {count}/{total}" + (f" ({count / total:.0%})" if total else ""))


if __name__ == "__main__":
    main()
