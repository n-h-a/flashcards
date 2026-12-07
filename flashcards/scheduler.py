"""SM-2 spaced repetition, adapted to four ratings (Again / Hard / Good / Easy)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

from .models import Progress

AGAIN, HARD, GOOD, EASY = 1, 2, 3, 4
RATINGS = {AGAIN: "Again", HARD: "Hard", GOOD: "Good", EASY: "Easy"}

MIN_EASE = 1.3
# Our 1-4 ratings mapped onto SM-2's 0-5 quality scale.
_QUALITY = {AGAIN: 2, HARD: 3, GOOD: 4, EASY: 5}
# How much a mature interval grows for each passing rating.
_HARD_FACTOR = 1.2
_EASY_BONUS = 1.3


def review(progress: Progress | None, rating: int, today: date) -> Progress:
    """Return the new progress after rating an item. Does not modify the input."""
    if rating not in RATINGS:
        raise ValueError(f"rating must be 1-4, got {rating!r}")

    p = replace(progress) if progress else Progress()

    if rating == AGAIN:
        if p.reps > 0:
            p.lapses += 1
        p.reps = 0
        p.interval = 1
    else:
        p.reps += 1
        if p.reps == 1:
            p.interval = 1
        elif p.reps == 2:
            p.interval = 6
        else:
            factor = {HARD: _HARD_FACTOR, GOOD: p.ease, EASY: p.ease * _EASY_BONUS}[rating]
            # Always grow by at least a day so a mature card never stalls.
            p.interval = max(p.interval + 1, round(p.interval * factor))

    q = _QUALITY[rating]
    p.ease = max(MIN_EASE, round(p.ease + 0.1 - (5 - q) * (0.08 + (5 - q) * 0.02), 2))

    p.first_reviewed = p.first_reviewed or today
    p.last_reviewed = today
    p.due = today + timedelta(days=p.interval)
    return p
