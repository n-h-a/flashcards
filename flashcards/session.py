"""Choosing what to study and running the interactive study loop."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from . import cloze, scheduler
from .grading import grade
from .models import Card, Deck, Progress

DEFAULT_NEW_LIMIT = 20
MULTILINE_ANSWER_WORDS = 10  # longer expected answers are typed over several lines


@dataclass
class ReviewItem:
    """One thing to be asked: a basic card, one cloze blank, or the reverse side of a card."""

    key: str  # progress key: "<id>", "<id>::c<n>" or "<id>::rev"
    card: Card
    prompt: str
    answer: str  # what a typed answer is compared against
    reveal: str  # what is shown after answering
    accept: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)


def review_items(card: Card, reverse: bool = False) -> list[ReviewItem]:
    if card.type == "cloze":
        if reverse:
            return []
        return [
            ReviewItem(
                key=f"{card.id}::c{n}",
                card=card,
                prompt=cloze.render(card.text, n),
                answer=cloze.answer(card.text, n),
                reveal=cloze.reveal(card.text, n),
            )
            for n in cloze.numbers(card.text)
        ]
    if reverse:
        if not card.reversible:
            return []
        return [ReviewItem(f"{card.id}::rev", card, prompt=card.back, answer=card.front, reveal=card.front)]
    return [
        ReviewItem(
            card.id, card, prompt=card.front, answer=card.back, reveal=card.back,
            accept=card.accept, keywords=card.keywords,
        )
    ]


@dataclass
class Selection:
    items: list[ReviewItem]
    new_waiting: int = 0  # new items held back by the daily limit


def select_items(
    deck: Deck,
    progress: dict[str, Progress],
    today: date,
    *,
    reverse: bool = False,
    tag: str | None = None,
    study_all: bool = False,
    new_limit: int = DEFAULT_NEW_LIMIT,
    limit: int | None = None,
    shuffle: bool = False,
    rng: random.Random | None = None,
) -> Selection:
    """Due items first (oldest due date first), then new items up to today's new-card limit."""
    items = [
        item
        for card in deck.cards
        if tag is None or tag in card.tags
        for item in review_items(card, reverse)
    ]

    new_waiting = 0
    if study_all:
        chosen = items
    else:
        due = [i for i in items if i.key in progress and (progress[i.key].due or today) <= today]
        due.sort(key=lambda i: progress[i.key].due or today)
        introduced_today = sum(1 for p in progress.values() if p.first_reviewed == today)
        allowed_new = max(0, new_limit - introduced_today)
        new = [i for i in items if i.key not in progress]
        new_waiting = max(0, len(new) - allowed_new)
        chosen = due + new[:allowed_new]

    if shuffle:
        (rng or random.Random()).shuffle(chosen)
    if limit is not None:
        chosen = chosen[:limit]
    return Selection(chosen, new_waiting)


@dataclass
class Summary:
    counts: dict[int, int] = field(default_factory=lambda: {r: 0 for r in scheduler.RATINGS})
    seconds: float = 0.0
    stopped_early: bool = False

    @property
    def reviewed(self) -> int:
        return sum(self.counts.values())

    def describe(self) -> str:
        if not self.reviewed:
            return "No cards reviewed."
        minutes, secs = divmod(round(self.seconds), 60)
        elapsed = f"{minutes}m {secs}s" if minutes else f"{secs}s"
        noun = "card" if self.reviewed == 1 else "cards"
        breakdown = ", ".join(f"{name} {self.counts[r]}" for r, name in scheduler.RATINGS.items())
        return f"Reviewed {self.reviewed} {noun} in {elapsed}: {breakdown}."


class Quit(Exception):
    """The user asked to stop the session."""


InputFn = Callable[[str], str]
OutputFn = Callable[[str], None]


def run_session(
    items: list[ReviewItem],
    progress: dict[str, Progress],
    save: Callable[[dict[str, Progress]], None],
    today: date,
    *,
    mode: str = "flip",
    input_fn: InputFn = input,
    output: OutputFn = print,
    clock: Callable[[], float] = time.monotonic,
) -> Summary:
    """Ask each item, update and save progress after every answer, and return a summary."""
    summary = Summary()
    start = clock()
    total = len(items)
    try:
        for index, item in enumerate(items, start=1):
            output(f"\n── {index}/{total} " + "─" * 30)
            output(item.prompt)
            if mode == "type":
                rating = _ask_typed(item, input_fn, output)
            else:
                rating = _ask_flip(item, input_fn, output)
            progress[item.key] = scheduler.review(progress.get(item.key), rating, today)
            save(progress)
            summary.counts[rating] += 1
    except (Quit, KeyboardInterrupt, EOFError):
        summary.stopped_early = True
        output("\nStopped. Progress so far is saved.")
    summary.seconds = clock() - start
    return summary


def _ask_flip(item: ReviewItem, input_fn: InputFn, output: OutputFn) -> int:
    _read(input_fn, "\n(Enter to reveal, q to quit) ")
    output(f"\n{item.reveal}\n")
    while True:
        choice = _read(input_fn, "Rate  1 Again · 2 Hard · 3 Good · 4 Easy  (q quit) > ")
        if choice in ("1", "2", "3", "4"):
            return int(choice)
        output("Please enter 1, 2, 3 or 4.")


def _ask_typed(item: ReviewItem, input_fn: InputFn, output: OutputFn) -> int:
    user_answer = _read_answer(item, input_fn, output)
    result = grade(user_answer, item.answer, item.accept, item.keywords)

    shown = "\n                ".join(user_answer.strip().splitlines()) or "(blank)"
    output(f"\nYour answer:    {shown}")
    output(f"Correct answer: {item.reveal}")
    output(f"{result.label}   (match {round(result.score * 100)}%)")
    if result.missing and result.verdict != "exact":
        output("Missing: " + ", ".join(result.missing))

    suggested = result.suggested_rating
    suggested_name = scheduler.RATINGS[suggested]
    while True:
        choice = _read(
            input_fn,
            f"\n[Enter] accept ({suggested_name})  [o] override: I was correct  "
            "[1-4] pick rating  [q] quit > ",
        )
        if choice == "":
            return suggested
        if choice == "o":
            return scheduler.GOOD
        if choice in ("1", "2", "3", "4"):
            return int(choice)
        output("Please press Enter, o, 1-4 or q.")


def _read_answer(item: ReviewItem, input_fn: InputFn, output: OutputFn) -> str:
    """Single line for short answers; several lines (ended by an empty line) for long ones."""
    long_answer = "\n" in item.answer or len(item.answer.split()) > MULTILINE_ANSWER_WORDS
    if not long_answer:
        answer = input_fn("\nYour answer (q to quit) > ")
        if answer.strip().lower() == "q":
            raise Quit
        return answer

    output("\nYour answer (finish with an empty line; q to quit):")
    lines: list[str] = []
    while True:
        try:
            line = input_fn("> ")
        except EOFError:
            if lines:
                break  # Ctrl+D ends a multi-line answer
            raise
        if not line.strip():
            if lines:
                break
            continue
        if not lines and line.strip().lower() == "q":
            raise Quit
        lines.append(line)
    return "\n".join(lines)


def _read(input_fn: InputFn, prompt: str) -> str:
    choice = input_fn(prompt).strip().lower()
    if choice == "q":
        raise Quit
    return choice
