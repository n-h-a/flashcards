# flashcards

A local command-line flashcard tool. Cards are plain JSON you can edit by hand, and
reviews are scheduled with spaced repetition (SM-2), so cards you know show up less often.

- **Flip mode:** see the front, reveal the back, rate yourself.
- **Type mode:** type the answer and get graded. Typos and a few missed words are
  forgiven, and you can always override the grade.
- **Cloze cards:** fill-in-the-blank, e.g. `The {{c1::mitochondria}} is the powerhouse of the cell.`

Python 3.10+, no dependencies.

## Setup

Run from the project folder:

```
python3 -m flashcards <command>
```

Or install it once to get a `flashcards` command that works anywhere:

```
pip3 install -e .
```

The examples below use `flashcards`.

## Quick start

```
flashcards deck new biology
flashcards add biology
flashcards study biology
```

## Commands

| Command | What it does |
|---|---|
| `deck new <deck>` | Create an empty deck. |
| `deck list` | List decks with card, due and new counts. `deck` alone does the same. |
| `add <deck>` | Add cards interactively, one after another. |
| `list <deck> [--tag T]` | List cards with their ID, type and next due date. |
| `edit <deck> <card-id>` | Edit one card field by field. Enter keeps a value; `-` clears a list. |
| `edit <deck>` | Open the deck file in `$VISUAL` / `$EDITOR` (default `vi`) and check it on close. |
| `delete <deck> <card-id> [-y]` | Delete a card and its progress. `-y` skips the confirmation. |
| `study <deck> [options]` | Study cards that are due today. |

### `add` options

Without options, `add` prompts for every field. With options, it adds one card directly:

```
flashcards add biology --front "What does the mitochondria do?" \
  --back "Produces ATP through cellular respiration" \
  --keyword ATP --keyword "cellular respiration" --tag cells
flashcards add biology --cloze "The {{c1::mitochondria}} is the {{c2::powerhouse}} of the cell."
```

| Option | Meaning |
|---|---|
| `--front`, `--back` | A basic card. Both are required. |
| `--cloze TEXT` | A cloze card instead. |
| `--keyword K` | An idea a typed answer must mention. Repeatable. |
| `--accept A` | Another answer that counts as correct. Repeatable. |
| `--tag T` | Repeatable. |
| `--reversible` | Also study this card back-to-front. |

### `study` options

| Option | Meaning |
|---|---|
| `--mode flip\|type` | `flip` (default) or `type` your answers. |
| `--all` | Study every card, not just the ones due. |
| `--limit N` | Stop after N cards. |
| `--new-limit N` | New cards per deck per day (default 20). |
| `--tag T` | Only cards with this tag. |
| `--shuffle` | Random order. Default: overdue cards first, then new ones. |
| `--reverse` | Show the back, answer with the front. Only cards marked `reversible`. |

During a session, rate each card **1** Again, **2** Hard, **3** Good, **4** Easy.
In type mode, press **Enter** to accept the suggested rating, **o** to override it as
correct, or **1–4** to choose. Press **q** or **Ctrl+C** to stop; progress is saved after
every card.

For long answers (more than 10 words), type mode accepts several lines; finish with an
empty line.

### Global option

`--data-dir DIR` goes before the command and uses another data folder:
`flashcards --data-dir ~/other deck list`. The `FLASHCARDS_DIR` environment variable does
the same.

## How typed answers are graded

Capitalization, punctuation and articles (a/an/the) are ignored.

- **Short answers (up to 4 words):** compared letter by letter. 85% similar passes, so
  `mitocondria` counts for `mitochondria`.
- **Longer answers:** checked for their important words (small words like "of" are
  ignored). 75% of them must appear; a word with a typo still counts.
- **`keywords`:** if a card has them, only those are checked.
- **Numbers** must match exactly.

The grader compares words, not meaning, so a correct answer in your own words can score
low. Use `keywords`, `accept` or the override for those cards. Thresholds are constants at
the top of [flashcards/grading.py](flashcards/grading.py).

## Data

Everything is saved in the project's `data/` folder:

```
data/
├── decks/<deck>.json   your cards, safe to edit by hand
└── progress.json       review schedule, managed by the tool
```

A deck file:

```json
{
  "name": "biology",
  "cards": [
    {
      "id": "b7f2",
      "type": "basic",
      "front": "What does the mitochondria do?",
      "back": "Produces ATP through cellular respiration",
      "keywords": ["ATP", "cellular respiration"],
      "accept": [],
      "tags": ["cells"],
      "reversible": false
    },
    {
      "id": "c91a",
      "type": "cloze",
      "text": "The {{c1::mitochondria}} is the {{c2::powerhouse::building?}} of the cell."
    }
  ]
}
```

- Only `front`/`back` (basic) or `text` (cloze) are required. Other fields are optional.
- Leave out `id` when adding cards by hand; one is filled in on the next run.
- Each cloze blank is reviewed separately. `{{c2::answer::hint}}` shows the hint in the blank.
- If the file has a mistake (bad JSON, duplicate IDs, empty fields), the tool lists every
  problem with its location.

## Development

```
python3 -m pytest
```

| Module | Role |
|---|---|
| `cli.py` | Commands and prompts |
| `session.py` | Picking due cards and the study loop |
| `scheduler.py` | SM-2 scheduling |
| `grading.py` | Typed-answer grading |
| `cloze.py` | Parsing and rendering cloze cards |
| `storage.py` | Loading, validating and saving JSON |
| `models.py` | Data types |

See [PLAN.md](PLAN.md) for the design and what's next (import/export, `stats`, `clean`).
