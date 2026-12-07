from datetime import date, timedelta

import pytest

from flashcards.models import Progress
from flashcards.scheduler import AGAIN, EASY, GOOD, HARD, MIN_EASE, review

TODAY = date(2026, 12, 6)


def test_new_card_good_is_due_tomorrow():
    p = review(None, GOOD, TODAY)
    assert p.interval == 1
    assert p.due == TODAY + timedelta(days=1)
    assert p.first_reviewed == TODAY == p.last_reviewed
    assert p.ease == 2.5


def test_intervals_grow_1_6_then_by_ease():
    p = review(None, GOOD, TODAY)
    p = review(p, GOOD, TODAY)
    assert p.interval == 6
    p = review(p, GOOD, TODAY)
    assert p.interval == 15  # 6 * 2.5


def test_again_resets_and_counts_a_lapse():
    p = review(review(review(None, GOOD, TODAY), GOOD, TODAY), GOOD, TODAY)
    p = review(p, AGAIN, TODAY)
    assert (p.reps, p.interval, p.lapses) == (0, 1, 1)
    assert p.ease < 2.5


def test_hard_grows_slower_than_good_and_easy_faster():
    base = Progress(ease=2.5, interval=10, reps=3)
    hard, good, easy = (review(base, r, TODAY).interval for r in (HARD, GOOD, EASY))
    assert hard < good < easy


def test_ease_never_drops_below_minimum():
    p = None
    for _ in range(20):
        p = review(p, AGAIN, TODAY)
    assert p.ease == MIN_EASE


def test_review_does_not_modify_input():
    original = Progress(ease=2.5, interval=6, reps=2)
    review(original, GOOD, TODAY)
    assert original == Progress(ease=2.5, interval=6, reps=2)


def test_invalid_rating():
    with pytest.raises(ValueError):
        review(None, 5, TODAY)
