"""Reading and writing decks and progress as JSON.

By default data lives in ``<project>/data``; override with ``--data-dir`` or
``$FLASHCARDS_DIR``. Layout::

    <data dir>/
      decks/<deck>.json   cards, meant to be edited by hand
      progress.json       review state, managed by the tool: {deck: {item key: {...}}}
"""

from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
from contextlib import suppress
from pathlib import Path

from . import cloze
from .models import CARD_KEYS, CARD_TYPES, Card, Deck, Progress

# <project>/data, next to the flashcards/ package, regardless of the current folder.
DEFAULT_DIR = Path(__file__).resolve().parent.parent / "data"
ENV_VAR = "FLASHCARDS_DIR"
DECK_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


class StorageError(Exception):
    """A problem with the files on disk, worded for the user."""


def resolve_data_dir(cli_value: str | None = None) -> Path:
    raw = cli_value or os.environ.get(ENV_VAR) or str(DEFAULT_DIR)
    return Path(raw).expanduser()


def atomic_write_json(path: Path, data) -> None:
    """Write JSON to a temp file, then rename it over ``path`` so a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


def read_json(path: Path):
    text = path.read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise StorageError(f"{path}: invalid JSON at line {e.lineno}, column {e.colno}: {e.msg}") from None


def new_id(existing: set[str]) -> str:
    nbytes = 2
    for attempt in range(1000):
        if attempt and attempt % 50 == 0:
            nbytes += 1  # deck is getting crowded; use longer IDs
        candidate = secrets.token_hex(nbytes)
        if candidate not in existing:
            return candidate
    raise RuntimeError("could not generate a unique card id")


class Store:
    def __init__(self, root: Path):
        self.root = root
        self.decks_dir = root / "decks"
        self.progress_path = root / "progress.json"

    # ----- decks -------------------------------------------------------------

    def deck_path(self, name: str) -> Path:
        if not DECK_NAME_RE.match(name):
            raise StorageError(
                f"invalid deck name {name!r}: use letters, digits, '-' and '_' (starting with a letter or digit)"
            )
        return self.decks_dir / f"{name}.json"

    def deck_names(self) -> list[str]:
        if not self.decks_dir.is_dir():
            return []
        return sorted(p.stem for p in self.decks_dir.glob("*.json") if DECK_NAME_RE.match(p.stem))

    def deck_exists(self, name: str) -> bool:
        return self.deck_path(name).exists()

    def create_deck(self, name: str) -> Deck:
        if self.deck_exists(name):
            raise StorageError(f"deck {name!r} already exists")
        deck = Deck(name=name)
        self.save_deck(deck)
        return deck

    def load_deck(self, name: str) -> Deck:
        """Load and validate a deck. Cards without an id get one, and the file is saved."""
        path = self.deck_path(name)
        if not path.exists():
            raise StorageError(f"no deck named {name!r} (looked for {path})")
        deck, backfilled = parse_deck(read_json(path), name, path)
        if backfilled:
            self.save_deck(deck)
        return deck

    def save_deck(self, deck: Deck) -> None:
        atomic_write_json(self.deck_path(deck.name), deck.to_dict())

    # ----- progress ------------------------------------------------------------

    def load_all_progress(self) -> dict[str, dict[str, Progress]]:
        if not self.progress_path.exists():
            return {}
        raw = read_json(self.progress_path)
        if not isinstance(raw, dict):
            raise StorageError(f"{self.progress_path}: expected an object of decks")
        try:
            return {
                deck: {key: Progress.from_dict(entry) for key, entry in items.items()}
                for deck, items in raw.items()
            }
        except (AttributeError, TypeError, ValueError) as e:
            raise StorageError(f"{self.progress_path}: malformed progress entry ({e})") from None

    def load_progress(self, deck_name: str) -> dict[str, Progress]:
        return self.load_all_progress().get(deck_name, {})

    def save_progress(self, deck_name: str, entries: dict[str, Progress]) -> None:
        everything = self.load_all_progress()
        everything[deck_name] = entries
        atomic_write_json(
            self.progress_path,
            {deck: {k: p.to_dict() for k, p in items.items()} for deck, items in everything.items()},
        )


def parse_deck(raw, name: str, path: Path) -> tuple[Deck, bool]:
    """Validate raw JSON into a Deck. Returns (deck, whether any ids were filled in).

    Collects every problem and raises them together, so a hand-edited file can
    be fixed in one pass.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("cards", []), list):
        raise StorageError(f'{path}: expected an object like {{"name": "...", "cards": [...]}}')

    errors: list[str] = []
    cards: list[Card] = []
    for i, raw_card in enumerate(raw.get("cards", []), start=1):
        card = _parse_card(raw_card, i, errors)
        if card:
            cards.append(card)

    seen: dict[str, int] = {}
    for i, card in enumerate(cards, start=1):
        if card.id and card.id in seen:
            errors.append(f'card #{i}: duplicate id "{card.id}" (also used by card #{seen[card.id]})')
        seen.setdefault(card.id, i)

    if errors:
        raise StorageError(f"{path} has problems:\n" + "\n".join(f"  - {e}" for e in errors))

    backfilled = False
    existing = {c.id for c in cards if c.id}
    for card in cards:
        if not card.id:
            card.id = new_id(existing)
            existing.add(card.id)
            backfilled = True

    extra = {k: v for k, v in raw.items() if k not in ("name", "cards")}
    return Deck(name=name, cards=cards, extra=extra), backfilled


def _parse_card(raw, index: int, errors: list[str]) -> Card | None:
    where = f"card #{index}"
    if not isinstance(raw, dict):
        errors.append(f"{where}: expected an object")
        return None

    card_id = raw.get("id", "")
    if not isinstance(card_id, str):
        errors.append(f'{where}: "id" must be a string')
        return None
    if card_id:
        where = f'{where} (id "{card_id}")'

    card_type = raw.get("type", "basic")
    if card_type not in CARD_TYPES:
        errors.append(f'{where}: unknown type {card_type!r} (use "basic" or "cloze")')
        return None

    def text_field(key: str) -> str:
        value = raw.get(key, "")
        if not isinstance(value, str):
            errors.append(f'{where}: "{key}" must be a string')
            return ""
        return value

    def list_field(key: str) -> list[str]:
        value = raw.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            errors.append(f'{where}: "{key}" must be a list of strings')
            return []
        return value

    card = Card(
        id=card_id,
        type=card_type,
        front=text_field("front"),
        back=text_field("back"),
        text=text_field("text"),
        keywords=list_field("keywords"),
        accept=list_field("accept"),
        tags=list_field("tags"),
        reversible=bool(raw.get("reversible", False)),
        extra={k: v for k, v in raw.items() if k not in CARD_KEYS},
    )

    if card_type == "basic":
        if not card.front.strip():
            errors.append(f'{where}: "front" is empty')
        if not card.back.strip():
            errors.append(f'{where}: "back" is empty')
    elif not cloze.numbers(card.text):
        errors.append(f'{where}: cloze "text" has no deletions like {{{{c1::answer}}}}')

    return card
