"""A lorebook's identity by what its entries say: the fingerprint that tells
"the same book" apart from "a book with the same name".

Provenance cannot do this. Of 47 real SillyTavern worlds exported from Matt's
install (2026-12-29), 42 were the book of a card already in the archive, and five
of those carried no trace of where they came from. Titles are worse: a fork keeps
its parent's name, and a clone goes by any name at all. So two books are the
same book when their entries say the same things -- which is what this hashes.

WHAT COUNTS, AND WHAT DOES NOT
Each entry is reduced to its text: the comment (its title), the primary and
secondary keys, and the content. Whitespace is folded and the `[Lorebook title] `
prefix the JanitorAI mapper puts on a multi-book card's comments is dropped, so
the same book reads the same on a card it shares with four others and on its own.
Activation settings -- order, depth, probability, position -- are left out: they
are what a user tunes in SillyTavern without changing what the book is, and
counting them would split one book into a version per tweak. Entry order is left
out too (the entries are sorted before hashing), because SillyTavern re-keys and
re-sorts a world freely.

Derived, never stored as an identity. Nothing persists a fingerprint as a key, so
changing what counts here changes only how new arrivals are matched.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from typing import Any

_PREFIX_RE = re.compile(r"^\[[^\]]*\]\s*")
_SPACE_RE = re.compile(r"\s+")


def _text(value: Any) -> str:
    return _SPACE_RE.sub(" ", value).strip() if isinstance(value, str) else ""


def _keys(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return sorted(k for k in (_text(v) for v in value) if k)


def entry_print(entry: Any) -> tuple[str, list[str], list[str], str]:
    """One entry's text, normalized: (comment, keys, secondary keys, content).
    Reads the V2 `character_book` field names (`keys`, `secondary_keys`)."""
    if not isinstance(entry, dict):
        return ("", [], [], "")
    return (
        _PREFIX_RE.sub("", _text(entry.get("comment"))),
        _keys(entry.get("keys")),
        _keys(entry.get("secondary_keys")),
        _text(entry.get("content")),
    )


def fingerprint(entries: Iterable[Any]) -> str:
    """The fingerprint of a run of V2 entries: equal for the same book, order
    and activation settings aside. 16 hex chars -- a display and match key, not a
    security boundary."""
    prints = sorted(json.dumps(entry_print(e), ensure_ascii=False) for e in entries)
    return hashlib.sha256("\n".join(prints).encode("utf-8")).hexdigest()[:16]
