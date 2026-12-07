"""Command-line entry point: ``flashcards <command> ...``."""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
from datetime import date

from . import cloze, scheduler
from .models import Card, Deck
from .session import DEFAULT_NEW_LIMIT, review_items, run_session, select_items
from .storage import Store, StorageError, new_id, resolve_data_dir


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 1
    store = Store(resolve_data_dir(args.data_dir))
    try:
        return args.func(store, args) or 0
    except StorageError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.")
        return 130


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="flashcards", description="Study with flashcards from the terminal.")
    p.add_argument(
        "--data-dir",
        help="where decks and progress are stored (default: $FLASHCARDS_DIR or the project's data/ folder)",
    )
    sub = p.add_subparsers(title="commands", metavar="<command>")

    deck = sub.add_parser("deck", help="create or list decks")
    deck_sub = deck.add_subparsers(title="deck commands", metavar="<deck command>")
    d = deck_sub.add_parser("new", help="create an empty deck")
    d.add_argument("name")
    d.set_defaults(func=cmd_deck_new)
    d = deck_sub.add_parser("list", help="list decks with card and due counts")
    d.set_defaults(func=cmd_deck_list)
    deck.set_defaults(func=cmd_deck_list)

    a = sub.add_parser("add", help="add cards (prompts for fields unless --front/--back or --cloze is given)")
    a.add_argument("deck")
    a.add_argument("--front")
    a.add_argument("--back")
    a.add_argument("--cloze", metavar="TEXT", help="add a cloze card, e.g. 'The {{c1::sun}} is a star'")
    a.add_argument("--tag", action="append", default=[], help="repeatable")
    a.add_argument("--keyword", action="append", default=[], help="idea a typed answer must mention; repeatable")
    a.add_argument("--accept", action="append", default=[], help="another accepted answer; repeatable")
    a.add_argument("--reversible", action="store_true", help="also study this card back-to-front")
    a.set_defaults(func=cmd_add)

    ls = sub.add_parser("list", help="list the cards in a deck")
    ls.add_argument("deck")
    ls.add_argument("--tag")
    ls.set_defaults(func=cmd_list)

    e = sub.add_parser("edit", help="edit one card, or open the whole deck file in $EDITOR")
    e.add_argument("deck")
    e.add_argument("card_id", nargs="?")
    e.set_defaults(func=cmd_edit)

    rm = sub.add_parser("delete", help="delete a card and its progress")
    rm.add_argument("deck")
    rm.add_argument("card_id")
    rm.add_argument("-y", "--yes", action="store_true", help="don't ask for confirmation")
    rm.set_defaults(func=cmd_delete)

    s = sub.add_parser("study", help="study due cards")
    s.add_argument("deck")
    s.add_argument("--mode", choices=("flip", "type"), default="flip",
                   help="flip: reveal and self-rate (default); type: type the answer and get graded")
    s.add_argument("--all", dest="study_all", action="store_true", help="study every card, due or not")
    s.add_argument("--limit", type=_positive_int, help="stop after this many cards")
    s.add_argument("--new-limit", type=_non_negative_int, default=DEFAULT_NEW_LIMIT,
                   help=f"new cards per day (default {DEFAULT_NEW_LIMIT})")
    s.add_argument("--tag", help="only cards with this tag")
    s.add_argument("--shuffle", action="store_true")
    s.add_argument("--reverse", action="store_true", help="show the back, answer with the front (reversible cards only)")
    s.set_defaults(func=cmd_study)
    return p


# ----- commands ---------------------------------------------------------------


def cmd_deck_new(store: Store, args) -> int:
    store.create_deck(args.name)
    print(f"Created deck '{args.name}' at {store.deck_path(args.name)}")
    return 0


def cmd_deck_list(store: Store, args) -> int:
    names = store.deck_names()
    if not names:
        print(f"No decks yet in {store.root}. Create one with: flashcards deck new <name>")
        return 0
    today = date.today()
    all_progress = store.load_all_progress()
    for name in names:
        try:
            deck = store.load_deck(name)
        except StorageError:
            print(f"{name:20} ⚠ file has errors; run 'flashcards list {name}' to see them")
            continue
        progress = all_progress.get(name, {})
        items = [i for c in deck.cards for i in review_items(c)]
        due = sum(1 for i in items if i.key in progress and (progress[i.key].due or today) <= today)
        new = sum(1 for i in items if i.key not in progress)
        print(f"{name:20} {len(deck.cards):4} cards   {due:4} due   {new:4} new")
    return 0


def cmd_add(store: Store, args) -> int:
    deck = store.load_deck(args.deck)
    if args.cloze or args.front or args.back:
        card = _card_from_flags(args)
        _add_card(store, deck, card)
        return 0

    print(f"Adding cards to '{deck.name}'. Press Ctrl+C when you're done.")
    added = 0
    try:
        while True:
            _add_card(store, deck, _prompt_new_card())
            added += 1
            if not _confirm("Add another?", default=True):
                break
    except (KeyboardInterrupt, EOFError):
        print()  # the card being typed is discarded; earlier ones are already saved
    print(f"Done. Added {added} card(s) to '{deck.name}'.")
    return 0


def cmd_list(store: Store, args) -> int:
    deck = store.load_deck(args.deck)
    progress = store.load_progress(deck.name)
    cards = [c for c in deck.cards if args.tag is None or args.tag in c.tags]
    if not cards:
        print("No cards." if args.tag is None else f"No cards tagged '{args.tag}'.")
        return 0
    for card in cards:
        keys = [i.key for i in review_items(card)]
        dues = [progress[k].due for k in keys if k in progress and progress[k].due]
        status = "new" if not dues else f"due {min(dues).isoformat()}"
        tags = f"  #{' #'.join(card.tags)}" if card.tags else ""
        print(f"{card.id:6} {card.type:5}  {_truncate(card.summary, 60):60}  {status}{tags}")
    print(f"\n{len(cards)} card(s)")
    return 0


def cmd_edit(store: Store, args) -> int:
    if args.card_id is None:
        return _edit_deck_file(store, args.deck)

    deck = store.load_deck(args.deck)
    card = deck.find(args.card_id)
    if card is None:
        raise StorageError(f"no card with id '{args.card_id}' in deck '{deck.name}'")
    print("Press Enter to keep a value. For lists, enter '-' to clear.")
    if card.type == "cloze":
        card.text = _prompt_keep("Text", card.text, validate=_validate_cloze)
    else:
        card.front = _prompt_keep("Front", card.front)
        card.back = _prompt_keep("Back", card.back)
        card.keywords = _prompt_keep_list("Keywords", card.keywords, sep=",")
        card.accept = _prompt_keep_list("Other accepted answers", card.accept, sep=";")
        card.reversible = _confirm("Reversible?", default=card.reversible)
    card.tags = _prompt_keep_list("Tags", card.tags, sep=",")
    store.save_deck(deck)
    print(f"Saved card {card.id}.")
    return 0


def cmd_delete(store: Store, args) -> int:
    deck = store.load_deck(args.deck)
    card = deck.find(args.card_id)
    if card is None:
        raise StorageError(f"no card with id '{args.card_id}' in deck '{deck.name}'")
    if not args.yes and not _confirm(f"Delete {card.id}: {_truncate(card.summary, 50)}?", default=False):
        print("Kept.")
        return 0
    deck.cards.remove(card)
    store.save_deck(deck)
    progress = store.load_progress(deck.name)
    kept = {k: p for k, p in progress.items() if k != card.id and not k.startswith(f"{card.id}::")}
    if len(kept) != len(progress):
        store.save_progress(deck.name, kept)
    print(f"Deleted card {card.id}.")
    return 0


def cmd_study(store: Store, args) -> int:
    deck = store.load_deck(args.deck)
    progress = store.load_progress(deck.name)
    today = date.today()
    selection = select_items(
        deck, progress, today,
        reverse=args.reverse, tag=args.tag, study_all=args.study_all,
        new_limit=args.new_limit, limit=args.limit, shuffle=args.shuffle,
    )
    if not selection.items:
        if args.reverse and not any(c.reversible for c in deck.cards):
            print('No reversible cards. Mark cards with "reversible": true to study them in reverse.')
        else:
            print(f"Nothing due in '{deck.name}' today. Use --all to study everything anyway.")
        _note_waiting(selection.new_waiting, args.new_limit)
        return 0

    mode = "typing your answers" if args.mode == "type" else "flip mode"
    print(f"Studying '{deck.name}': {len(selection.items)} card(s), {mode}. Ctrl+C or q to stop.")
    summary = run_session(
        selection.items, progress,
        save=lambda p: store.save_progress(deck.name, p),
        today=today, mode=args.mode,
    )
    print(f"\n{summary.describe()}")
    _note_waiting(selection.new_waiting, args.new_limit)
    return 0


# ----- helpers ----------------------------------------------------------------


def _card_from_flags(args) -> Card:
    if args.cloze:
        if args.front or args.back:
            raise StorageError("use either --cloze or --front/--back, not both")
        problem = _validate_cloze(args.cloze)
        if problem:
            raise StorageError(f"--cloze text {problem}")
        return Card(id="", type="cloze", text=args.cloze, tags=args.tag)
    if not (args.front and args.back):
        raise StorageError("a basic card needs both --front and --back")
    return Card(
        id="", front=args.front, back=args.back, tags=args.tag,
        keywords=args.keyword, accept=args.accept, reversible=args.reversible,
    )


def _prompt_new_card() -> Card:
    card_type = ""
    while card_type not in ("basic", "cloze"):
        card_type = input("\nType [basic/cloze] (basic): ").strip().lower() or "basic"
    if card_type == "cloze":
        print("Wrap each blank like {{c1::answer}} (optional hint: {{c1::answer::hint}}).")
        text = _prompt_required("Text", validate=_validate_cloze)
        tags = _split(input("Tags (comma-separated, optional): "), ",")
        return Card(id="", type="cloze", text=text, tags=tags)
    front = _prompt_required("Front")
    back = _prompt_required("Back")
    keywords = _split(input("Keywords a typed answer must mention (comma-separated, optional): "), ",")
    accept = _split(input("Other accepted answers (separate with ';', optional): "), ";")
    tags = _split(input("Tags (comma-separated, optional): "), ",")
    reversible = _confirm("Also study it in reverse (back → front)?", default=False)
    return Card(id="", front=front, back=back, keywords=keywords, accept=accept, tags=tags, reversible=reversible)


def _add_card(store: Store, deck: Deck, card: Card) -> None:
    card.id = new_id({c.id for c in deck.cards})
    deck.cards.append(card)
    store.save_deck(deck)
    print(f"Added card {card.id}.")


def _edit_deck_file(store: Store, name: str) -> int:
    path = store.deck_path(name)
    if not path.exists():
        raise StorageError(f"no deck named {name!r}")
    editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vi"
    while True:
        subprocess.run([*shlex.split(editor), str(path)], check=False)
        try:
            deck = store.load_deck(name)
        except StorageError as e:
            print(f"\n{e}")
            if _confirm("Open the file again to fix it?", default=True):
                continue
            print("Left the file as is. Studying this deck will fail until it's fixed.")
            return 1
        print(f"Deck '{name}' looks good: {len(deck.cards)} card(s).")
        return 0


def _note_waiting(new_waiting: int, new_limit: int) -> None:
    if new_waiting:
        print(f"{new_waiting} more new card(s) are waiting (daily limit {new_limit}; raise it with --new-limit).")


def _validate_cloze(text: str) -> str | None:
    if not cloze.numbers(text):
        return "needs at least one blank like {{c1::answer}}"
    return None


def _prompt_required(label: str, validate=None) -> str:
    while True:
        value = input(f"{label}: ").strip()
        problem = "can't be empty" if not value else (validate(value) if validate else None)
        if not problem:
            return value
        print(f"  {label} {problem}.")


def _prompt_keep(label: str, current: str, validate=None) -> str:
    while True:
        value = input(f"{label} [{_truncate(current, 50)}]: ").strip()
        if not value:
            return current
        problem = validate(value) if validate else None
        if not problem:
            return value
        print(f"  {label} {problem}.")


def _prompt_keep_list(label: str, current: list[str], sep: str) -> list[str]:
    shown = f"{sep} ".join(current) if current else "none"
    value = input(f"{label} [{_truncate(shown, 50)}]: ").strip()
    if not value:
        return current
    if value == "-":
        return []
    return _split(value, sep)


def _confirm(question: str, default: bool) -> bool:
    hint = "Y/n" if default else "y/N"
    while True:
        answer = input(f"{question} [{hint}] ").strip().lower()
        if not answer:
            return default
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False


def _split(value: str, sep: str) -> list[str]:
    return [part.strip() for part in value.split(sep) if part.strip()]


def _truncate(text: str, width: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= width else text[: width - 1] + "…"


def _positive_int(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def _non_negative_int(value: str) -> int:
    n = int(value)
    if n < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return n
