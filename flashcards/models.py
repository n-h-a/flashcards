"""Core data types: cards, decks, and per-item review progress."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

CARD_TYPES = ("basic", "cloze")

# Keys the tool understands on a card. Anything else in a hand-edited card is
# kept in `extra` and written back untouched.
CARD_KEYS = ("id", "type", "front", "back", "text", "keywords", "accept", "tags", "reversible")


@dataclass
class Card:
    id: str
    type: str = "basic"
    front: str = ""
    back: str = ""
    text: str = ""  # cloze cards only
    keywords: list[str] = field(default_factory=list)
    accept: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    reversible: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def summary(self) -> str:
        """One-line description used in listings and prompts."""
        text = self.text if self.type == "cloze" else self.front
        return " ".join(text.split())

    def to_dict(self) -> dict:
        d: dict = {"id": self.id, "type": self.type}
        if self.type == "cloze" or self.text:
            d["text"] = self.text
        if self.type == "basic" or self.front or self.back:
            d["front"] = self.front
            d["back"] = self.back
        if self.keywords:
            d["keywords"] = list(self.keywords)
        if self.accept:
            d["accept"] = list(self.accept)
        if self.tags:
            d["tags"] = list(self.tags)
        if self.reversible:
            d["reversible"] = True
        d.update(self.extra)
        return d


@dataclass
class Deck:
    name: str
    cards: list[Card] = field(default_factory=list)
    extra: dict = field(default_factory=dict)

    def find(self, card_id: str) -> Card | None:
        return next((c for c in self.cards if c.id == card_id), None)

    def to_dict(self) -> dict:
        d: dict = {"name": self.name}
        d.update(self.extra)
        d["cards"] = [c.to_dict() for c in self.cards]
        return d


@dataclass
class Progress:
    """Spaced-repetition state for one review item (a card, a cloze blank, or a reverse side)."""

    ease: float = 2.5
    interval: int = 0  # days
    reps: int = 0  # consecutive successful reviews
    lapses: int = 0  # times forgotten after being learned
    due: date | None = None
    first_reviewed: date | None = None
    last_reviewed: date | None = None

    def to_dict(self) -> dict:
        return {
            "ease": self.ease,
            "interval": self.interval,
            "reps": self.reps,
            "lapses": self.lapses,
            "due": _iso(self.due),
            "first_reviewed": _iso(self.first_reviewed),
            "last_reviewed": _iso(self.last_reviewed),
        }

    @classmethod
    def from_dict(cls, d: dict) -> Progress:
        return cls(
            ease=float(d.get("ease", 2.5)),
            interval=int(d.get("interval", 0)),
            reps=int(d.get("reps", 0)),
            lapses=int(d.get("lapses", 0)),
            due=_date(d.get("due")),
            first_reviewed=_date(d.get("first_reviewed")),
            last_reviewed=_date(d.get("last_reviewed")),
        )


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def _date(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None
