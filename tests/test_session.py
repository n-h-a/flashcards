from datetime import date, timedelta

from flashcards.models import Card, Deck, Progress
from flashcards.session import review_items, run_session, select_items

TODAY = date(2026, 12, 6)


def make_deck():
    return Deck("bio", [
        Card(id="a", front="Powerhouse of the cell?", back="mitochondria", tags=["cells"]),
        Card(id="b", front="Gas plants release?", back="oxygen", reversible=True),
        Card(id="c", type="cloze", text="{{c1::DNA}} stores {{c2::genetic information}}"),
    ])


def scripted(*answers):
    """An input function that returns the given answers in order."""
    it = iter(answers)

    def fake_input(prompt=""):
        try:
            return next(it)
        except StopIteration:
            raise EOFError from None

    return fake_input


def test_review_items_expand_cloze_and_reverse():
    deck = make_deck()
    keys = [i.key for c in deck.cards for i in review_items(c)]
    assert keys == ["a", "b", "c::c1", "c::c2"]
    reverse_keys = [i.key for c in deck.cards for i in review_items(c, reverse=True)]
    assert reverse_keys == ["b::rev"]
    assert review_items(deck.cards[2])[0].prompt == "[...] stores genetic information"


def test_select_due_first_then_new_within_limit():
    deck = make_deck()
    progress = {
        "b": Progress(due=TODAY - timedelta(days=2), first_reviewed=TODAY - timedelta(days=10)),
        "a": Progress(due=TODAY + timedelta(days=3), first_reviewed=TODAY - timedelta(days=10)),
    }
    selection = select_items(deck, progress, TODAY, new_limit=1)
    assert [i.key for i in selection.items] == ["b", "c::c1"]
    assert selection.new_waiting == 1


def test_new_limit_counts_cards_already_introduced_today():
    deck = make_deck()
    progress = {"a": Progress(due=TODAY + timedelta(days=1), first_reviewed=TODAY)}
    selection = select_items(deck, progress, TODAY, new_limit=2)
    assert [i.key for i in selection.items] == ["b"]


def test_select_all_tag_and_limit():
    deck = make_deck()
    future = {"a": Progress(due=TODAY + timedelta(days=9))}
    assert len(select_items(deck, future, TODAY, study_all=True).items) == 4
    assert [i.key for i in select_items(deck, {}, TODAY, tag="cells").items] == ["a"]
    assert len(select_items(deck, {}, TODAY, limit=2).items) == 2


def test_flip_session_rates_and_saves_after_each_card():
    deck = make_deck()
    items = select_items(deck, {}, TODAY).items[:2]
    progress, saves, out = {}, [], []
    summary = run_session(
        items, progress, save=lambda p: saves.append(dict(p)), today=TODAY,
        input_fn=scripted("", "3", "", "1"), output=out.append,
    )
    assert summary.reviewed == 2
    assert summary.counts == {1: 1, 2: 0, 3: 1, 4: 0}
    assert len(saves) == 2
    assert progress["a"].due == TODAY + timedelta(days=1)
    assert "mitochondria" in "\n".join(out)


def test_typed_session_suggests_rating_and_allows_override():
    deck = make_deck()
    items = select_items(deck, {}, TODAY).items[:2]
    progress = {}
    out = []
    summary = run_session(
        items, progress, save=lambda p: None, today=TODAY, mode="type",
        # card a: typo, accept suggested Good; card b: wrong, override as correct
        input_fn=scripted("mitocondria", "", "carbon dioxide", "o"), output=out.append,
    )
    text = "\n".join(out)
    assert "Close enough" in text and "Not quite" in text
    assert summary.counts[3] == 2


def test_quitting_stops_early_but_keeps_earlier_answers():
    deck = make_deck()
    items = select_items(deck, {}, TODAY).items
    progress = {}
    summary = run_session(
        items, progress, save=lambda p: None, today=TODAY,
        input_fn=scripted("", "4", "q"), output=lambda s: None,
    )
    assert summary.stopped_early
    assert summary.reviewed == 1
    assert list(progress) == ["a"]


def test_q_at_the_answer_prompt_quits_in_type_mode():
    deck = make_deck()
    items = select_items(deck, {}, TODAY).items
    progress = {}
    summary = run_session(
        items, progress, save=lambda p: None, today=TODAY, mode="type",
        input_fn=scripted("mitochondria", "", "q"), output=lambda s: None,
    )
    assert summary.stopped_early
    assert list(progress) == ["a"]


def test_long_answers_are_typed_over_several_lines():
    card = Card(id="x", front="Explain photosynthesis",
                back="Plants convert sunlight water and carbon dioxide into glucose and oxygen in chloroplasts")
    items = review_items(card)
    out = []
    summary = run_session(
        items, {}, save=lambda p: None, today=TODAY, mode="type",
        input_fn=scripted("plants convert sunlight water and carbon dioxide",
                          "into glucose and oxygen in chloroplasts", "", ""),
        output=out.append,
    )
    assert summary.reviewed == 1
    assert "finish with an empty line" in "\n".join(out)
