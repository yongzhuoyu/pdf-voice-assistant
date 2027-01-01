"""The grading check's own logic; running it for real needs an API key."""

import json

from app.grading import Grade, PractiseError
from eval import run_grading_eval as check


def test_every_key_point_in_the_set_is_quoted_from_its_passage():
    passages = json.loads(check.SET_PATH.read_text(encoding="utf-8"))["passages"]
    cases = {c["id"]: c for c in check.load_cases()}
    for item in passages:
        loaded = cases[item["cases"][0]["id"]]["question"].points
        assert len(loaded) == len(item["key_points"]), item["child_id"]
    assert len(cases) == sum(len(item["cases"]) for item in passages)  # ids are unique
    assert {c["expected"] for c in cases.values()} == {"correct", "partial", "incorrect"}


def test_rates_count_wrongly_passed_and_wrongly_failed_answers():
    expected = {"right": "correct", "strict": "correct", "lenient": "partial",
                "close": "partial", "wrong": "incorrect", "refused": "incorrect"}
    given = {"right": ["covered", "covered"], "strict": ["covered", "missing"],
             "lenient": ["covered", "covered"], "close": ["missing", "missing"],
             "wrong": ["missing", "missing"]}

    def grade(question, passage, answer):
        if answer == "refused":
            raise PractiseError("declined", 422)
        return Grade(given[answer], [], hint="")

    cases = [{"id": a, "answer": a, "expected": e, "question": None, "passage": ""}
             for a, e in expected.items()]
    assert check.summarise(check.run(cases, grade)) == {
        "false pass": (1, 3),     # lenient, out of lenient, close and wrong
        "false fail": (1, 2),     # strict, out of right and strict
        "exact verdict": (2, 5),  # right and wrong
        "errors": (1, 6),
    }
