import json
from datetime import date
from pathlib import Path

import pytest

from flashcards.models import Card, Progress
from flashcards.storage import Store, StorageError, resolve_data_dir


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)


def write_deck(store, name, data):
    store.decks_dir.mkdir(parents=True, exist_ok=True)
    path = store.deck_path(name)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def test_create_save_and_load_round_trip(store):
    deck = store.create_deck("bio")
    deck.cards.append(Card(id="a1", front="Q", back="A", tags=["cells"], reversible=True))
    deck.cards.append(Card(id="c1", type="cloze", text="The {{c1::sun}} is a star"))
    store.save_deck(deck)

    loaded = store.load_deck("bio")
    assert loaded.cards == deck.cards
    assert store.deck_names() == ["bio"]


def test_create_existing_deck_fails(store):
    store.create_deck("bio")
    with pytest.raises(StorageError, match="already exists"):
        store.create_deck("bio")


def test_invalid_deck_name(store):
    with pytest.raises(StorageError, match="invalid deck name"):
        store.deck_path("../escape")


def test_missing_ids_are_backfilled_and_saved(store):
    path = write_deck(store, "bio", {"cards": [{"front": "Q", "back": "A"}]})
    deck = store.load_deck("bio")
    assert deck.cards[0].id
    assert json.loads(path.read_text())["cards"][0]["id"] == deck.cards[0].id


def test_unknown_fields_are_preserved(store):
    path = write_deck(store, "bio", {"cards": [{"front": "Q", "back": "A", "source": "ch. 3"}]})
    store.load_deck("bio")  # triggers a save because the id was missing
    assert json.loads(path.read_text())["cards"][0]["source"] == "ch. 3"


def test_json_syntax_error_reports_line_and_column(store):
    write_deck(store, "bio", '{\n  "cards": [\n    {"front": "Q",}\n  ]\n}')
    with pytest.raises(StorageError, match=r"line 3, column"):
        store.load_deck("bio")


def test_all_validation_problems_reported_together(store):
    write_deck(store, "bio", {"cards": [
        {"id": "x", "front": "Q", "back": "A"},
        {"id": "x", "front": "Q2", "back": "A2"},
        {"id": "y", "front": "", "back": "A"},
        {"id": "z", "type": "cloze", "text": "no blanks here"},
        {"id": "w", "type": "image"},
    ]})
    with pytest.raises(StorageError) as excinfo:
        store.load_deck("bio")
    message = str(excinfo.value)
    assert 'duplicate id "x"' in message
    assert '"front" is empty' in message
    assert "no deletions" in message
    assert "unknown type 'image'" in message


def test_progress_is_kept_per_deck(store):
    p = Progress(interval=6, reps=2, due=date(2026, 12, 12), first_reviewed=date(2026, 12, 1))
    store.save_progress("bio", {"a1": p})
    store.save_progress("spanish", {"a1": Progress()})
    assert store.load_progress("bio") == {"a1": p}
    assert store.load_progress("spanish") == {"a1": Progress()}
    assert store.load_progress("other") == {}


def test_atomic_write_leaves_no_temp_files(store):
    store.create_deck("bio")
    store.save_progress("bio", {})
    leftovers = [p.name for p in store.root.rglob(".*.tmp")]
    assert leftovers == []


def test_resolve_data_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("FLASHCARDS_DIR", str(tmp_path / "env"))
    assert resolve_data_dir("/explicit") .as_posix() == "/explicit"
    assert resolve_data_dir(None) == tmp_path / "env"


def test_default_data_dir_is_the_project_data_folder(monkeypatch):
    monkeypatch.delenv("FLASHCARDS_DIR", raising=False)
    project = Path(__file__).resolve().parent.parent
    assert resolve_data_dir(None) == project / "data"
