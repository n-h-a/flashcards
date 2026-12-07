"""Lenient grading of typed answers.

The grader compares text, not meaning. It forgives typos, capitalization,
punctuation, articles and a few missed words, and suggests a rating that the
user can always override.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .scheduler import AGAIN, GOOD, HARD

ARTICLES = {"a", "an", "the"}
STOPWORDS = ARTICLES | {
    "and", "or", "of", "to", "in", "on", "at", "by", "for", "with", "from", "as",
    "is", "are", "was", "were", "be", "been", "it", "its", "that", "this", "which",
    "into", "onto", "where", "when", "so", "can", "has", "have", "do", "does",
}

SHORT_ANSWER_WORDS = 4  # answers this short are also compared character by character
# Character similarity is strict: "cell" vs "call" is 75% alike but a different word.
CHAR_CORRECT_THRESHOLD = 0.85
# Word coverage is looser: missing 1 important word in 4 still counts.
COVERAGE_CORRECT_THRESHOLD = 0.75
PARTIAL_THRESHOLD = 0.5
WORD_MATCH_THRESHOLD = 0.8  # how alike two words must be to count as a typo of each other

EXACT, CLOSE, PARTIAL, WRONG = "exact", "close", "partial", "wrong"
LABELS = {
    EXACT: "✅ Correct",
    CLOSE: "✅ Close enough",
    PARTIAL: "🟡 Partly correct",
    WRONG: "❌ Not quite",
}
_SUGGESTED = {EXACT: GOOD, CLOSE: GOOD, PARTIAL: HARD, WRONG: AGAIN}


@dataclass(frozen=True)
class GradeResult:
    verdict: str
    score: float  # 0.0 - 1.0
    missing: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        return LABELS[self.verdict]

    @property
    def suggested_rating(self) -> int:
        return _SUGGESTED[self.verdict]


def normalize(text: str) -> str:
    """Lowercase, drop punctuation and articles, collapse whitespace."""
    text = text.lower()
    text = re.sub(r"[’'`]", "", text)  # don't -> dont
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(w for w in text.split() if w not in ARTICLES)


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def grade(
    user_answer: str,
    answer: str,
    accept: list[str] | tuple[str, ...] = (),
    keywords: list[str] | tuple[str, ...] = (),
) -> GradeResult:
    """Grade a typed answer against the expected answer.

    ``accept`` lists other answers that also count. When ``keywords`` is given,
    only those ideas are checked for (after an exact-match check).
    """
    user_norm = normalize(user_answer)
    user_words = user_norm.split()
    if not user_words:
        return GradeResult(WRONG, 0.0, [])

    candidates = [c for c in (answer, *accept) if normalize(c)]
    if any(normalize(c) == user_norm for c in candidates):
        return GradeResult(EXACT, 1.0)

    if keywords:
        missing = [k for k in keywords if not _phrase_found(k, user_norm, user_words)]
        return _result(1 - len(missing) / len(keywords), COVERAGE_CORRECT_THRESHOLD, missing)

    results = [_grade_candidate(normalize(c), user_norm, user_words) for c in candidates]
    if not results:
        return GradeResult(WRONG, 0.0, [])
    return max(results, key=lambda r: (_RANK[r.verdict], r.score))


_RANK = {WRONG: 0, PARTIAL: 1, CLOSE: 2, EXACT: 3}


def _result(score: float, correct_at: float, missing: list[str], shown: float | None = None) -> GradeResult:
    """Pick a verdict from ``score``. ``shown`` is the percentage displayed, if different."""
    if score >= correct_at:
        verdict = CLOSE
    elif score >= PARTIAL_THRESHOLD:
        verdict = PARTIAL
    else:
        verdict = WRONG
    return GradeResult(verdict, round(score if shown is None else shown, 2), missing)


def _grade_candidate(cand_norm: str, user_norm: str, user_words: list[str]) -> GradeResult:
    cand_words = cand_norm.split()
    content = _content_words(cand_words)
    closeness = [_best_match(w, user_words) for w in content]
    missing = [w for w, c in zip(content, closeness) if c == 0.0]
    # The verdict counts a typo'd word as found; the shown score reflects how close it was.
    by_words = _result(
        1 - len(missing) / len(content), COVERAGE_CORRECT_THRESHOLD, missing,
        shown=sum(closeness) / len(content),
    )

    if len(cand_words) <= SHORT_ANSWER_WORDS and _numbers(cand_words) <= _numbers(user_words):
        # Short answers: a whole-string typo check catches things like "mitocondria".
        # Skipped when numbers differ, so "1945" never passes for "1954".
        by_chars = _result(similarity(user_norm, cand_norm), CHAR_CORRECT_THRESHOLD, missing)
        return max(by_words, by_chars, key=lambda r: (_RANK[r.verdict], r.score))
    return by_words


def _content_words(words: list[str]) -> list[str]:
    content = [w for w in words if w not in STOPWORDS]
    return content or words


def _numbers(words: list[str]) -> set[str]:
    return {w for w in words if any(ch.isdigit() for ch in w)}


def _best_match(word: str, user_words: list[str]) -> float:
    """1.0 if the word was typed exactly, its similarity if typed with a typo, else 0.0."""
    if word in user_words:
        return 1.0
    if any(ch.isdigit() for ch in word):
        return 0.0  # numbers must match exactly
    best = max((similarity(word, u) for u in user_words), default=0.0)
    return best if best >= WORD_MATCH_THRESHOLD else 0.0


def _word_found(word: str, user_words: list[str]) -> bool:
    return _best_match(word, user_words) > 0.0


def _phrase_found(phrase: str, user_norm: str, user_words: list[str]) -> bool:
    phrase_norm = normalize(phrase)
    if not phrase_norm:
        return True
    if re.search(rf"\b{re.escape(phrase_norm)}\b", user_norm):
        return True
    return all(_word_found(w, user_words) for w in _content_words(phrase_norm.split()))
