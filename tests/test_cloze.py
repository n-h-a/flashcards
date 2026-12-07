from flashcards import cloze

TEXT = "The {{c1::mitochondria}} is the {{c2::powerhouse::building?}} of the cell."


def test_numbers():
    assert cloze.numbers(TEXT) == [1, 2]
    assert cloze.numbers("no blanks") == []


def test_render_blanks_only_the_requested_deletion():
    assert cloze.render(TEXT, 1) == "The [...] is the powerhouse of the cell."
    assert cloze.render(TEXT, 2) == "The mitochondria is the [building?] of the cell."


def test_answer_and_reveal():
    assert cloze.answer(TEXT, 2) == "powerhouse"
    assert cloze.reveal(TEXT, 1) == "The [mitochondria] is the powerhouse of the cell."


def test_same_number_used_twice():
    text = "{{c1::Paris}} is the capital of {{c1::France}}."
    assert cloze.numbers(text) == [1]
    assert cloze.render(text, 1) == "[...] is the capital of [...]."
    assert cloze.answer(text, 1) == "Paris, France"
