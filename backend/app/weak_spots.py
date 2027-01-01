"""Remembers how each practised passage went and when to ask about it again.

One JSON file per document, in the document's folder, so removing the book
removes its practice history too.
"""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path

from app import config, library

# Held around every load, change and save, like the library's registry lock.
_lock = threading.Lock()


@dataclass
class Spot:
    box: int  # 1 = ask again soonest
    due: str  # ISO date, e.g. "2027-01-04"
    verdict: str
    confident: bool
    confident_error: bool  # sure of a wrong answer, on either attempt
    overridden: bool = False  # the learner disputed the verdict
    questions: list[str] = field(default_factory=list)  # so a re-test asks a new one


def today() -> date:
    return date.today()


def load(doc_id: str) -> dict[str, Spot]:
    """Every practised passage of a document, keyed by child chunk id."""
    path = _path(doc_id)
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {child_id: Spot(**spot) for child_id, spot in data.items()}


def next_box(box: int, verdict: str, first_try: bool) -> int:
    """Up one box if right unaided, the same box if right after a hint, else back to 1."""
    if verdict != "correct":
        return 1
    return min(box + 1, len(config.REVIEW_GAPS_DAYS)) if first_try else box


def save_result(doc_id: str, child_id: str, *, box: int, verdict: str, confident: bool,
                confident_error: bool, question: str, overridden: bool = False) -> Spot:
    """Put the passage in a box and set the day it is next due."""
    with _lock:
        spots = load(doc_id)
        earlier = spots[child_id].questions if child_id in spots else []
        spot = Spot(
            box=box,
            due=(today() + timedelta(days=config.REVIEW_GAPS_DAYS[box - 1])).isoformat(),
            verdict=verdict, confident=confident, confident_error=confident_error,
            overridden=overridden,
            questions=[q for q in earlier if q != question] + [question],
        )
        spots[child_id] = spot
        _save(doc_id, spots)
    return spot


def due_order(spot: Spot) -> tuple:
    """Sort key: longest overdue first, then confident errors, then lower boxes."""
    return spot.due, not spot.confident_error, spot.box


def _path(doc_id: str) -> Path:
    return library.DOCS_DIR / doc_id / "practise.json"


def _save(doc_id: str, spots: dict[str, Spot]) -> None:
    path = _path(doc_id)
    if not path.parent.exists():  # the book was removed while the answer was being graded
        return
    # Write then rename, so a crash can't leave half a file.
    tmp = path.with_suffix(".json.tmp")
    data = {child_id: asdict(spot) for child_id, spot in spots.items()}
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
