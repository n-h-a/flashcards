"""Cloze deletions: ``{{c1::answer}}`` or ``{{c1::answer::hint}}``."""

from __future__ import annotations

import re

CLOZE_RE = re.compile(r"\{\{c(\d+)::(.*?)(?:::(.*?))?\}\}", re.DOTALL)


def numbers(text: str) -> list[int]:
    """The distinct cloze numbers in the text, in ascending order."""
    return sorted({int(m.group(1)) for m in CLOZE_RE.finditer(text)})


def render(text: str, n: int) -> str:
    """The prompt: deletion ``n`` blanked out, all other deletions shown as plain text."""

    def sub(m: re.Match) -> str:
        if int(m.group(1)) != n:
            return m.group(2)
        hint = m.group(3)
        return f"[{hint}]" if hint else "[...]"

    return CLOZE_RE.sub(sub, text)


def answer(text: str, n: int) -> str:
    """The expected answer for deletion ``n`` (several blanks with the same number are joined)."""
    return ", ".join(m.group(2) for m in CLOZE_RE.finditer(text) if int(m.group(1)) == n)


def reveal(text: str, n: int) -> str:
    """The full sentence with deletion ``n`` marked in brackets."""

    def sub(m: re.Match) -> str:
        return f"[{m.group(2)}]" if int(m.group(1)) == n else m.group(2)

    return CLOZE_RE.sub(sub, text)
