"""Which lorebooks a card's embedded book was folded from, and the same book with
some of them taken out.

A card embeds exactly one `character_book`, so a card with five attached JanitorAI
lorebooks carries all of their entries in one list. The builders record where
each lorebook's run of entries sits: `character_book.extensions.jai_sources`, one
`{id, title, entry_count}` per lorebook, in the order their entries were appended
(`aspect.cards.lorebook.LorebookMapper.map`, `aspect.sources.saucepan.character_book`).
That record is all this module needs to cut one lorebook back out.

SLICED BY POSITION, NEVER BY TEXT
The entries are matched to their lorebook by where they sit, not by the `[Title]`
prefix the JAI mapper puts on each comment: a handful of real multi-book cards
carry entries without it. Position is only trustworthy while the counts still add
up to the book's length, so a card whose counts do not tile it exactly -- a book
edited by hand since it was built -- reports no lorebooks at all and is never cut.
Measured on the production archive (2026-12-10): all 397 cards with
`jai_sources` tile exactly.

NOTHING HERE WRITES A CARD
This is the export-time half of "turn a lorebook off": the archive keeps every
card exactly as acquired, and the download route hands out a filtered copy. See
`aspect.state.lorebook_toggles` for where the switches live.
"""

from __future__ import annotations

import base64
import copy
import json
import re
from dataclasses import dataclass
from typing import Any
from typing import Final
from typing import Literal

from aspect.cards import pngtools

# The key namespace each lorebook id lives in. JanitorAI script ids and saucepan
# lorebook ids are both uuids, but they name different things; DataCat mirrors
# JanitorAI's scripts, so its ids share JanitorAI's namespace.
Source = Literal["jai", "saucepan"]
JAI: Final = "jai"
SAUCEPAN: Final = "saucepan"

# How many entry names a lorebook's preview carries: enough to tell what a book
# is when it has no title, short enough to keep the index small.
PREVIEW_ENTRIES = 4


@dataclass(frozen=True, slots=True)
class LoreRef:
    """One lorebook's run of entries within a card's book."""

    key: str  # "<namespace>:<id>" -- what a toggle is stored under
    source: Source
    lorebook_id: str
    title: str
    entry_count: int
    start: int  # index of its first entry in the card's book
    depth: int | float | None = None
    preview: tuple[str, ...] = ()


def key_for(source: str, lorebook_id: str) -> str:
    return f"{source}:{lorebook_id}"


def _namespace(data: dict[str, Any]) -> Source:
    extensions = data.get("extensions")
    jai = extensions.get("jai") if isinstance(extensions, dict) else None
    kind = jai.get("sourceKind") if isinstance(jai, dict) else None
    return SAUCEPAN if isinstance(kind, str) and kind.startswith("saucepan") else JAI


def _book(data: dict[str, Any]) -> tuple[dict[str, Any], list[Any], list[Any]] | None:
    book = data.get("character_book")
    if not isinstance(book, dict):
        return None
    entries = book.get("entries")
    extensions = book.get("extensions")
    sources = extensions.get("jai_sources") if isinstance(extensions, dict) else None
    if not isinstance(entries, list) or not entries or not isinstance(sources, list) or not sources:
        return None
    return book, entries, sources


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


_PREFIX_RE = re.compile(r"^\[[^\]]*\]\s*")


def _entry_label(entry: Any) -> str:
    """A short human label for one entry: its name, else its comment without the
    `[Lorebook title]` prefix, else its first key."""
    if not isinstance(entry, dict):
        return ""
    for field in ("name", "comment"):
        value = entry.get(field)
        if isinstance(value, str) and (text := _PREFIX_RE.sub("", value).strip()):
            return text[:80]
    keys = entry.get("keys")
    if isinstance(keys, list) and keys and isinstance(keys[0], str):
        return keys[0].strip()[:80]
    return ""


def refs(data: dict[str, Any]) -> tuple[LoreRef, ...]:
    """The lorebooks this card's book was folded from, in book order.

    Empty when the card has no book, no `jai_sources`, or counts that do not add
    up to its entries exactly -- the three cases where slicing by position would
    be a guess. A source with no id is still counted (so the later slices land in
    the right place) but is not returned: there is nothing to key a toggle on."""
    parsed = _book(data)
    if parsed is None:
        return ()
    _book_obj, entries, sources = parsed
    counts = [_count(s.get("entry_count")) if isinstance(s, dict) else None for s in sources]
    if any(c is None for c in counts) or sum(c for c in counts if c is not None) != len(entries):
        return ()

    namespace = _namespace(data)
    out: list[LoreRef] = []
    start = 0
    for source, count in zip(sources, counts, strict=True):
        assert count is not None
        lorebook_id = source.get("id")
        if isinstance(lorebook_id, str) and lorebook_id.strip() and count:
            title = source.get("title")
            depth = source.get("depth")
            labels = (_entry_label(e) for e in entries[start : start + count])
            out.append(
                LoreRef(
                    key=key_for(namespace, lorebook_id.strip()),
                    source=namespace,
                    lorebook_id=lorebook_id.strip(),
                    title=title.strip() if isinstance(title, str) else "",
                    entry_count=count,
                    start=start,
                    depth=depth if isinstance(depth, int | float) and not isinstance(depth, bool) else None,
                    preview=tuple(label for label in labels if label)[:PREVIEW_ENTRIES],
                )
            )
        start += count
    return tuple(out)


def without(data: dict[str, Any], disabled: frozenset[str] | set[str]) -> tuple[dict[str, Any], int]:
    """`data` with every entry of each `disabled` lorebook removed, and how many
    entries went.

    Returns `data` itself, untouched, when nothing applies. Otherwise a deep copy,
    with `jai_sources` trimmed to the lorebooks that stayed (so the exported card
    can still be taken apart the same way), `scan_depth` recomputed from what is
    left when the sources record depths, and `character_book` dropped altogether
    when no entries remain."""
    card_refs = refs(data)
    dropped = [r for r in card_refs if r.key in disabled]
    if not dropped:
        return data, 0

    out = copy.deepcopy(data)
    book = out["character_book"]
    entries: list[Any] = book["entries"]
    sources: list[Any] = book["extensions"]["jai_sources"]
    drop_starts = {r.start for r in dropped}

    kept_entries: list[Any] = []
    kept_sources: list[Any] = []
    start = 0
    for source in sources:
        count = source["entry_count"]
        if start not in drop_starts or not count:
            kept_entries.extend(entries[start : start + count])
            kept_sources.append(source)
        start += count

    removed = len(entries) - len(kept_entries)
    if not kept_entries:
        del out["character_book"]
        return out, removed

    book["entries"] = kept_entries
    book["extensions"]["jai_sources"] = kept_sources
    depths = [s.get("depth") for s in kept_sources if isinstance(s.get("depth"), int | float)]
    if depths and any(isinstance(s.get("depth"), int | float) for s in sources):
        book["scan_depth"] = max(depths)
    return out, removed


def filter_png(png: bytes, disabled: frozenset[str] | set[str]) -> tuple[bytes, int]:
    """The card PNG with the `disabled` lorebooks cut out of its embedded book,
    and how many entries went. Returns `png` unchanged when nothing applies.

    Not `pngtools.embed_card`: that rebuilds the envelope from the spec header
    plus `data`, which is right for a patch but would drop whatever else an
    imported card kept at its root. An export should differ from the stored card
    only in the entries it leaves out, so the stored envelope is kept as it is
    and only `data` -- and its V2 top-level mirror, when there is one -- changes.
    The pixel chunks are untouched either way."""
    parsed = pngtools.read_envelope(png)
    if parsed is None:
        return png, 0
    outer, data = parsed
    filtered, removed = without(data, disabled)
    if not removed:
        return png, 0

    envelope = dict(outer)
    if isinstance(outer.get("data"), dict):
        envelope["data"] = filtered
        if "character_book" in outer:
            if "character_book" in filtered:
                envelope["character_book"] = filtered["character_book"]
            else:
                del envelope["character_book"]
    else:
        envelope = filtered
    payload = base64.b64encode(json.dumps(envelope).encode("utf-8")).decode("ascii")
    keys = [k for k in ("chara", "ccv3") if k in pngtools.read_text_chunks(png)] or ["chara", "ccv3"]
    return pngtools.inject_text_chunks(png, dict.fromkeys(keys, payload)), removed
