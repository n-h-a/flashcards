from flashcards.cli import main
from flashcards.models import Progress
from flashcards.storage import Store


def run(tmp_path, *args):
    return main(["--data-dir", str(tmp_path), *args])


def test_add_cloze_without_blanks_is_rejected_and_deck_stays_valid(tmp_path, capsys):
    run(tmp_path, "deck", "new", "bio")
    assert run(tmp_path, "add", "bio", "--cloze", "no blanks here") == 1
    assert "--cloze text needs at least one blank" in capsys.readouterr().err
    assert Store(tmp_path).load_deck("bio").cards == []


def test_add_basic_and_cloze_cards(tmp_path):
    run(tmp_path, "deck", "new", "bio")
    assert run(tmp_path, "add", "bio", "--front", "Q", "--back", "A", "--tag", "t") == 0
    assert run(tmp_path, "add", "bio", "--cloze", "The {{c1::sun}} is a star") == 0
    cards = Store(tmp_path).load_deck("bio").cards
    assert [(c.type, c.tags) for c in cards] == [("basic", ["t"]), ("cloze", [])]


def test_deck_list_points_to_broken_deck(tmp_path, capsys):
    run(tmp_path, "deck", "new", "bio")
    (tmp_path / "decks" / "bio.json").write_text("{not json")
    run(tmp_path, "deck", "list")
    assert "run 'flashcards list bio' to see them" in capsys.readouterr().out


def test_delete_removes_card_and_its_progress(tmp_path):
    run(tmp_path, "deck", "new", "bio")
    run(tmp_path, "add", "bio", "--front", "Q", "--back", "A")
    run(tmp_path, "add", "bio", "--cloze", "The {{c1::sun}} is a {{c2::star}}")
    store = Store(tmp_path)
    basic, cloze_card = store.load_deck("bio").cards
    store.save_progress("bio", {
        basic.id: Progress(),
        f"{cloze_card.id}::c1": Progress(),
        f"{cloze_card.id}::c2": Progress(),
    })

    assert run(tmp_path, "delete", "bio", cloze_card.id, "-y") == 0
    assert [c.id for c in store.load_deck("bio").cards] == [basic.id]
    assert list(store.load_progress("bio")) == [basic.id]
