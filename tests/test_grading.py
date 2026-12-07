import pytest

from flashcards.grading import CLOSE, EXACT, PARTIAL, WRONG, grade, normalize
from flashcards.scheduler import AGAIN, GOOD, HARD


def test_normalize_ignores_case_punctuation_and_articles():
    assert normalize("The Mitochondria!") == "mitochondria"
    assert normalize("  Don't   stop,  believing. ") == "dont stop believing"


@pytest.mark.parametrize(
    "user, answer, verdict",
    [
        # exact after normalizing
        ("mitochondria", "Mitochondria", EXACT),
        ("the powerhouse of the cell", "The powerhouse of the cell.", EXACT),
        # typos in short answers
        ("mitocondria", "mitochondria", CLOSE),
        ("photosynthsis", "photosynthesis", CLOSE),
        ("powerhouse of the cel", "The powerhouse of the cell", CLOSE),
        # clearly wrong
        ("nucleus", "mitochondria", WRONG),
        ("", "mitochondria", WRONG),
        # numbers must match exactly
        ("1954", "1945", WRONG),
        ("in 1945", "1945", CLOSE),
    ],
)
def test_short_answers(user, answer, verdict):
    assert grade(user, answer).verdict == verdict


LONG = "A process where plants convert sunlight, water and carbon dioxide into glucose and oxygen"


def test_long_answer_with_a_few_missed_words_is_close_enough():
    user = "plants convert sunlight, water and carbon dioxide into glucose and oxygen"
    assert grade(user, LONG).verdict in (EXACT, CLOSE)


def test_long_answer_with_typos_and_reordering_is_close_enough():
    user = "plants take sunlite, carbon dioxde and water to make oxygen and glucose"
    result = grade(user, LONG)
    assert result.verdict == CLOSE


def test_long_answer_missing_half_is_partial_and_lists_missing_words():
    user = "plants convert sunlight and water into glucose"
    result = grade(user, LONG)
    assert result.verdict == PARTIAL
    assert "oxygen" in result.missing
    assert "plants" not in result.missing


def test_long_answer_unrelated_is_wrong():
    assert grade("it is how animals breathe", LONG).verdict == WRONG


def test_accepted_alternatives():
    assert grade("mitochondrion", "mitochondria", accept=["mitochondrion"]).verdict == EXACT
    assert grade("mitocondrion", "xyz", accept=["mitochondrion"]).verdict == CLOSE


def test_keywords_only_score_the_listed_ideas():
    answer = "Produces ATP through cellular respiration"
    keywords = ["ATP", "cellular respiration"]
    assert grade("it makes atp using cellular respiraton", answer, keywords=keywords).verdict == CLOSE
    partial = grade("it makes ATP", answer, keywords=keywords)
    assert partial.verdict == PARTIAL
    assert partial.missing == ["cellular respiration"]
    assert grade("it stores DNA", answer, keywords=keywords).verdict == WRONG


def test_typo_score_is_below_100_percent():
    result = grade("mitocondria", "mitochondria")
    assert result.verdict == CLOSE
    assert 0.85 <= result.score < 1.0


def test_suggested_ratings():
    assert grade("mitochondria", "mitochondria").suggested_rating == GOOD
    assert grade("mitocondria", "mitochondria").suggested_rating == GOOD
    assert grade("plants convert sunlight and water into glucose", LONG).suggested_rating == HARD
    assert grade("plants use sunlight to make glucose", LONG).suggested_rating == AGAIN
    assert grade("nucleus", "mitochondria").suggested_rating == AGAIN
