"""A SillyTavern World Info file, read as V2 `character_book` entries, and cut
into the lorebooks it holds.

THE FORMAT, AS MEASURED (47 real exports, ST 591f1ebe6, 2026-12-29)
`{"entries": {"<uid>": entry, ...}}`, the dict keyed by each entry's own `uid`,
with two optional top-level keys:

  * `name` -- the world's name. ST names a world by this, else by its filename
    (`src/endpoints/worldinfo.js`), and so does this module.
  * `originalData` -- present on a world ST imported from a card: the card's V2
    `character_book`, verbatim, as it was at import. **Frozen.** ST means to
    mirror edits into it (`setWIOriginalDataValue`), but looks its entries up by
    `uid` while V2 entries carry `id`, so nothing ever matches: edits, deletions
    and additions all leave it as imported. Entries are therefore read only from
    `entries`; `originalData` is the version the world started from, which an
    edited world hands over for free.

`originalData.name` is the card's book name, not the world's, and is junk often
enough (empty, "Lorebook", another character's name) never to be the default.
Its `extensions.jai_sources` -- the archive's own record of which JanitorAI
lorebooks a card's book was folded from -- is kept, and is what cuts a multi-book
card's world back into its books.

CONVERSION IS ST'S OWN
`convert_entries` is a verbatim port of `convertWorldInfoToCharacterBook`
(`src/endpoints/characters.js`), the function ST runs to embed a world in a card,
so an entry read here is the entry ST would put on a card. Keep it a port: a
"cleaner" mapping would be a second opinion on ST's format, and the archive hands
these back to ST. JS `??` reads as "missing or null"; a field the source lacks and
the port copies without a default is left out, as `JSON.stringify` drops an
`undefined`.

A plain V2 book (`entries` a list, e.g. a Chub lorebook download) is read as it
is, with its own `extensions.jai_sources`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any
from typing import Final
from typing import Literal

from aspect.cards import lore_print

# Worlds run to ~2 MB in the wild (a five-book composite of 262 entries).
MAX_BYTES: Final = 16 * 1024 * 1024

Origin = Literal["current", "original"]

_MISSING: Final = object()


class WorldError(ValueError):
    """The file is not a lorebook this module can read."""


@dataclass(frozen=True, slots=True)
class Source:
    """One `jai_sources` row: a lorebook's id, title and run length."""

    id: str
    title: str
    entry_count: int


@dataclass(frozen=True, slots=True)
class World:
    name: str
    """The world's name: its top-level `name`, else the filename without `.json`."""
    format: Literal["st_world", "v2_book"]
    entries: tuple[dict[str, Any], ...]
    """The world's entries as V2, in uid order."""
    original: tuple[dict[str, Any], ...] | None
    """`originalData.entries` -- the card's book as imported -- when there is one."""
    original_name: str
    description: str
    sources: tuple[Source, ...]

    @property
    def edited(self) -> bool:
        """Whether the world was changed after it was imported from a card."""
        return self.original is not None and lore_print.fingerprint(self.original) != lore_print.fingerprint(
            self.entries
        )


@dataclass(frozen=True, slots=True)
class Part:
    """A run of one of the world's entry lists: one version of one lorebook."""

    origin: Origin
    start: int
    count: int
    fingerprint: str


@dataclass(frozen=True, slots=True)
class Slot:
    """One lorebook the world holds, with its versions oldest first: the frozen
    original (when the world was edited) and then the world as it is."""

    source_id: str
    """The `jai_sources` id it carries, "" when it carries none."""
    source_title: str
    parts: tuple[Part, ...]


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def parse(raw: bytes, filename: str) -> World:
    if len(raw) > MAX_BYTES:
        raise WorldError(f"the file is {len(raw):,} bytes, over the {MAX_BYTES:,}-byte ceiling")
    try:
        blob = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WorldError(f"not valid JSON: {exc}") from exc
    if not isinstance(blob, dict):
        raise WorldError("not a lorebook: the file is not a JSON object")

    stem = PurePath(filename).stem.strip() if filename else ""
    entries = blob.get("entries")
    if isinstance(entries, dict):
        if not entries:
            raise WorldError("the lorebook has no entries")
        original = blob.get("originalData")
        original = original if isinstance(original, dict) else {}
        original_entries = original.get("entries")
        return World(
            name=_str(blob.get("name")) or stem or "Untitled lorebook",
            format="st_world",
            entries=tuple(convert_entries(entries)),
            original=tuple(e for e in original_entries if isinstance(e, dict))
            if isinstance(original_entries, list) and original_entries
            else None,
            original_name=_str(original.get("name")),
            description=_str(original.get("description")),
            sources=_sources(original),
        )
    if isinstance(entries, list):
        kept = tuple(e for e in entries if isinstance(e, dict))
        if not kept:
            raise WorldError("the lorebook has no entries")
        return World(
            name=_str(blob.get("name")) or stem or "Untitled lorebook",
            format="v2_book",
            entries=kept,
            original=None,
            original_name="",
            description=_str(blob.get("description")),
            sources=_sources(blob),
        )
    raise WorldError("not a SillyTavern lorebook: it has no `entries`")


def entries_of(world: World, origin: Origin) -> tuple[dict[str, Any], ...]:
    if origin == "original":
        return world.original or ()
    return world.entries


def part_entries(world: World, part: Part) -> tuple[dict[str, Any], ...]:
    return entries_of(world, part.origin)[part.start : part.start + part.count]


def _str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _sources(book: dict[str, Any]) -> tuple[Source, ...]:
    extensions = book.get("extensions")
    rows = extensions.get("jai_sources") if isinstance(extensions, dict) else None
    out: list[Source] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        count = row.get("entry_count")
        out.append(
            Source(
                id=_str(row.get("id")),
                title=_str(row.get("title")),
                entry_count=count if isinstance(count, int) and not isinstance(count, bool) and count >= 0 else -1,
            )
        )
    return tuple(out)


def _uid_order(key: str) -> tuple[int, int | str]:
    # JS iterates integer-like object keys in ascending numeric order, then the
    # rest in insertion order -- which `for (const index in entries)` follows.
    return (0, int(key)) if key.isdigit() else (1, 0)


# ---------------------------------------------------------------------------
# convertWorldInfoToCharacterBook, ported
# ---------------------------------------------------------------------------


def _get(entry: dict[str, Any], key: str) -> Any:
    return entry.get(key, _MISSING)


def _or(entry: dict[str, Any], key: str, default: Any) -> Any:
    """JS `entry[key] ?? default`."""
    value = entry.get(key)
    return default if value is None else value


def _loose_zero(value: Any) -> bool:
    """JS `value == 0`: true for 0, false, "0" and "" -- false for null/undefined."""
    if value is None or value is _MISSING:
        return False
    if isinstance(value, bool):
        return not value
    if isinstance(value, int | float):
        return value == 0
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return True
        try:
            return float(text) == 0
        except ValueError:
            return False
    return False


def convert_entry(entry: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    direct = (
        ("id", "uid"),
        ("keys", "key"),
        ("secondary_keys", "keysecondary"),
        ("comment", "comment"),
        ("content", "content"),
        ("constant", "constant"),
        ("selective", "selective"),
        ("insertion_order", "order"),
    )
    for target, source in direct:
        value = _get(entry, source)
        if value is not _MISSING:
            out[target] = value
    out["enabled"] = not entry.get("disable")
    out["position"] = "before_char" if _loose_zero(_get(entry, "position")) else "after_char"
    out["use_regex"] = True  # ST keys are always regex

    spread = entry.get("extensions")
    extensions: dict[str, Any] = dict(spread) if isinstance(spread, dict) else {}
    for target, source in (
        ("position", "position"),
        ("exclude_recursion", "excludeRecursion"),
        ("display_index", "displayIndex"),
    ):
        value = _get(entry, source)
        if value is _MISSING:
            extensions.pop(target, None)  # `{...ext, k: undefined}` serializes without k
        else:
            extensions[target] = value
    defaults: tuple[tuple[str, str, Any], ...] = (
        ("probability", "probability", None),
        ("useProbability", "useProbability", False),
        ("depth", "depth", 4),
        ("selectiveLogic", "selectiveLogic", 0),
        ("outlet_name", "outletName", ""),
        ("group", "group", ""),
        ("group_override", "groupOverride", False),
        ("group_weight", "groupWeight", None),
        ("prevent_recursion", "preventRecursion", False),
        ("delay_until_recursion", "delayUntilRecursion", False),
        ("scan_depth", "scanDepth", None),
        ("match_whole_words", "matchWholeWords", None),
        ("use_group_scoring", "useGroupScoring", False),
        ("case_sensitive", "caseSensitive", None),
        ("automation_id", "automationId", ""),
        ("role", "role", 0),
        ("vectorized", "vectorized", False),
        ("sticky", "sticky", None),
        ("cooldown", "cooldown", None),
        ("delay", "delay", None),
        ("match_persona_description", "matchPersonaDescription", False),
        ("match_character_description", "matchCharacterDescription", False),
        ("match_character_personality", "matchCharacterPersonality", False),
        ("match_character_depth_prompt", "matchCharacterDepthPrompt", False),
        ("match_scenario", "matchScenario", False),
        ("match_creator_notes", "matchCreatorNotes", False),
        ("triggers", "triggers", []),
        ("ignore_budget", "ignoreBudget", False),
    )
    for target, source, default in defaults:
        extensions[target] = _or(entry, source, default)
    out["extensions"] = extensions
    return out


def convert_entries(entries: dict[str, Any]) -> list[dict[str, Any]]:
    """A world's `entries` dict as V2 entries, in the order ST would emit them."""
    return [convert_entry(entries[key]) for key in sorted(entries, key=_uid_order) if isinstance(entries[key], dict)]


# ---------------------------------------------------------------------------
# Cutting a world into lorebooks
# ---------------------------------------------------------------------------


def _tiling(entries: tuple[dict[str, Any], ...] | None, sources: tuple[Source, ...]) -> list[tuple[int, int]] | None:
    """Each source's (start, count) when the counts add up to the list exactly
    and every source has an id -- the only case where position is trustworthy."""
    if not entries or not sources:
        return None
    if any(s.entry_count < 0 or not s.id for s in sources):
        return None
    if sum(s.entry_count for s in sources) != len(entries):
        return None
    out: list[tuple[int, int]] = []
    start = 0
    for source in sources:
        out.append((start, source.entry_count))
        start += source.entry_count
    return out


def _part(world: World, origin: Origin, start: int, count: int) -> Part:
    run = entries_of(world, origin)[start : start + count]
    return Part(origin=origin, start=start, count=count, fingerprint=lore_print.fingerprint(run))


def slots(world: World) -> list[Slot]:
    """The lorebooks this world holds, each with its versions oldest first.

    A multi-book world -- a card's book folded from several JanitorAI lorebooks
    -- is cut along its `jai_sources` when the counts tile it exactly, one slot
    per lorebook. Otherwise the world is one lorebook. Either way an edited
    world's frozen original comes first, as the version it was edited from,
    unless it says the same as the world does now."""
    current = _part(world, "current", 0, len(world.entries))
    original = _part(world, "original", 0, len(world.original)) if world.original and world.edited else None
    sources = world.sources

    if len(sources) > 1:
        current_tiles = _tiling(world.entries, sources)
        original_tiles = _tiling(world.original, sources) if original else None
        if current_tiles:
            out: list[Slot] = []
            for i, (source, (start, count)) in enumerate(zip(sources, current_tiles, strict=True)):
                if not count:
                    continue
                now = _part(world, "current", start, count)
                parts = [now]
                if original_tiles and original_tiles[i][1]:
                    then = _part(world, "original", *original_tiles[i])
                    if then.fingerprint != now.fingerprint:
                        parts.insert(0, then)
                out.append(Slot(source.id, source.title, tuple(parts)))
            return out
        if original_tiles:
            # Edited past the point its record lines up: the original still
            # cuts into its books, and the world as it is stays whole.
            out = [
                Slot(source.id, source.title, (_part(world, "original", start, count),))
                for source, (start, count) in zip(sources, original_tiles, strict=True)
                if count
            ]
            return [*out, Slot("", "", (current,))]
        return [Slot("", "", tuple(p for p in (original, current) if p))]

    # One source names the book this world was made from even when its count no
    # longer matches: an edit that grew the book left the stamp behind.
    single = sources[0] if len(sources) == 1 and sources[0].id else None
    return [
        Slot(
            single.id if single else "",
            single.title if single else "",
            tuple(p for p in (original, current) if p),
        )
    ]


def preview(entries: tuple[dict[str, Any], ...], limit: int = 4) -> list[str]:
    """The first few entry names, for telling books apart at a glance."""
    out: list[str] = []
    for entry in entries:
        label = lore_print.entry_print(entry)[0] or next(iter(lore_print.entry_print(entry)[1]), "")
        if label:
            out.append(label[:80])
        if len(out) >= limit:
            break
    return out
