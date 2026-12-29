"""`/api/v1/lorebooks` -- every lorebook the archive's cards were built from, and
the switch that leaves one out of downloaded cards.

Deliberately the small version of lorebook control. A lorebook here is one id as
the cards carrying it record it (`aspect.cards.lorebook_filter.refs`): no
de-duplication, no versions, no browsing of entries. Two copies of the same book
under different ids are two rows with two switches.

One more switch sits beside them, not per lorebook: the NSFW filter, which
drops every entry `aspect.cards.nsfw_entries` flags by its trigger words, from
every card, after the switched-off lorebooks are cut. It is how the explicit
entries mixed into otherwise useful books -- and in cards with no lorebook record
at all -- go too.

A lineage from the lorebook vault (`aspect.api.v1.lorebook_vault`) has a switch
too, and it is the one that wins: switching a lineage off cuts every card
lorebook it holds, whatever their own switches say. `effective_switches` is the
one place that expands it, and every reader below goes through it -- the
download, the card detail and this list -- so they cannot disagree.

A switch never touches a card. `GET /characters/{id}/png` reads the switched-off
set and cuts those lorebooks' entries out of the copy it sends -- see
`aspect.api.v1.characters.get_character_png`.

The client route is `/lore`, not `/lorebooks`: the server owns that top-level
prefix (`POST /lorebooks/existing`, the userscripts' cache check), and the SPA
catch-all 404s inside server-owned prefixes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from dataclasses import field
from typing import Any
from typing import Literal

from fastapi import APIRouter
from fastapi import HTTPException

from aspect.api.schemas import CardLorebookOut
from aspect.api.schemas import LorebookOut
from aspect.api.schemas import LorebooksOut
from aspect.api.schemas import LorebookToggleIn
from aspect.api.schemas import LorebookToggleOut
from aspect.api.schemas import LoreCutOut
from aspect.api.schemas import LoreExportOut
from aspect.api.schemas import NsfwFilterIn
from aspect.api.schemas import NsfwFilterOut
from aspect.api.v1 import _shared
from aspect.archive import catalog
from aspect.cards import lorebook_filter
from aspect.config import settings
from aspect.state import lorebook_toggles
from aspect.state import lorebook_vault as vault_state

router = APIRouter()
logger = logging.getLogger("aspect.api.v1.lorebooks")


def toggles() -> lorebook_toggles.LorebookToggles:
    """Built per call so tests that repoint `settings.disabled_lorebooks_file`
    are honoured."""
    return lorebook_toggles.LorebookToggles(settings.disabled_lorebooks_file)


class SwitchesError(Exception):
    """The switches, or the vault a switched-off lineage is read from, could
    not be read. A download refuses rather than guess."""


@dataclass(frozen=True, slots=True)
class LoreSwitches:
    disabled: frozenset[str]
    """The card lorebook keys a download cuts: each one switched off on its
    own, and each one a switched-off lineage holds."""
    nsfw_filter: bool
    stored: frozenset[str]
    """What `data/disabled_lorebooks.json` lists: card keys and lineage keys."""
    owners: dict[str, tuple[str, str]] = field(default_factory=dict)
    """Card key -> (lineage id, lineage name), when the vault was read."""

    def lineage_enabled(self, lineage_id: str) -> bool:
        return lorebook_toggles.lineage_key(lineage_id) not in self.stored


def effective_switches(*, with_lineages: bool = False) -> LoreSwitches:
    """The switches as a download applies them.

    The vault is read only when a lineage is switched off, or when the caller
    wants to know which lineage holds each card lorebook (`with_lineages`): an
    archive that never used the vault never pays for it, and a download never
    depends on a file it does not need."""
    try:
        switches = toggles().switches()
    except lorebook_toggles.TogglesError as exc:
        raise SwitchesError(str(exc)) from exc
    prefix = lorebook_toggles.LINEAGE_PREFIX
    off_lineages = {k[len(prefix) :] for k in switches.disabled if k.startswith(prefix)}
    disabled = {k for k in switches.disabled if not k.startswith(prefix)}
    owners: dict[str, tuple[str, str]] = {}
    if off_lineages or with_lineages:
        try:
            library = vault_state.LorebookVault(settings.lorebook_vault_dir).load()
        except vault_state.VaultError as exc:
            raise SwitchesError(f"lorebook vault unreadable: {exc}") from exc
        for lineage in library.lineages:
            for member in lineage.members:
                if member.startswith(vault_state.VERSION_PREFIX):
                    continue
                owners[member] = (lineage.id, lineage.name)
                if lineage.id in off_lineages:
                    disabled.add(member)
    return LoreSwitches(frozenset(disabled), switches.nsfw_filter, switches.disabled, owners)


def switches_or_500(*, with_lineages: bool = False) -> LoreSwitches:
    try:
        return effective_switches(with_lineages=with_lineages)
    except SwitchesError as exc:
        raise HTTPException(status_code=500, detail=f"lorebook switches unreadable: {exc}") from exc


def nsfw_reach(idx: catalog.ArchiveIndex, disabled: frozenset[str]) -> tuple[int, int]:
    """How many entries, on how many cards, the NSFW filter takes out that the
    switched-off lorebooks do not already."""
    entries = cards = 0
    for record in idx.cards():
        if not record.nsfw_entries:
            continue
        cut = lorebook_filter.cuts(record.lorebooks, record.nsfw_entries, disabled, nsfw=True)
        left = sum(1 for ref in cut.values() if ref is None)
        entries += left
        cards += bool(left)
    return entries, cards


def card_export(record: catalog.CardSummary) -> LoreExportOut | None:
    """What a download of this one card leaves out, for its detail page.

    Answered from the index record, never the file: the same `refs` and NSFW
    positions the download cuts by (`get_character_png` -> `filter_png`), so the
    page and the download cannot disagree. None when the card has no book, and
    when the switches cannot be read -- the download refuses then, and the page
    showing "everything is in" would be the one wrong answer."""
    if not record.lore_entry_count:
        return None
    try:
        switches = effective_switches()
    except SwitchesError:
        logger.warning("lorebook switches unreadable; %s shows no export status", record.filename, exc_info=True)
        return None
    cut = lorebook_filter.cuts(record.lorebooks, record.nsfw_entries, switches.disabled, nsfw=switches.nsfw_filter)
    return LoreExportOut(
        lorebooks=[
            CardLorebookOut(
                key=ref.key,
                title=ref.title or _text(_manifest_row(record, ref), "title", "name"),
                start=ref.start,
                entry_count=ref.entry_count,
                enabled=ref.key not in switches.disabled,
            )
            for ref in record.lorebooks
        ],
        cut=[
            LoreCutOut(index=i, reason="nsfw" if ref is None else "off", lorebook=None if ref is None else ref.key)
            for i, ref in sorted(cut.items())
        ],
    )


def _manifest_row(record: catalog.CardSummary, ref: lorebook_filter.LoreRef) -> dict[str, Any]:
    """What the card recorded about this lorebook beyond its run of entries: the
    JanitorAI script listing (`extensions.jai.scripts`) or the saucepan one
    (`extensions.jai.lorebooks`)."""
    jai = record.extensions.get("jai")
    if not isinstance(jai, dict):
        return {}
    rows = jai.get("scripts" if ref.source == lorebook_filter.JAI else "lorebooks")
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and row.get("id") == ref.lorebook_id:
            return row
    return {}


def _text(row: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


@dataclass
class _Acc:
    ref: lorebook_filter.LoreRef
    title: str = ""
    description: str = ""
    author: str = ""
    preview: tuple[str, ...] = ()
    counts: list[int] = field(default_factory=list)


def collect(
    idx: catalog.ArchiveIndex,
    disabled: frozenset[str],
    owners: dict[str, tuple[str, str]] | None = None,
) -> list[LorebookOut]:
    """Every lorebook any card carries, most widely used first.

    Each descriptive field comes from the most recently acquired card that has
    one -- a lorebook is renamed and re-described upstream over time, and the
    newest card is the closest to what it is now."""
    acc: dict[str, _Acc] = {}
    # Oldest first, so a later card overwrites what an earlier one said.
    records = sorted(
        (r for r in idx.cards() if r.lorebooks),
        key=lambda r: (r.create_date or r.linked_at, r.filename),
    )
    for record in records:
        for ref in record.lorebooks:
            entry = acc.setdefault(ref.key, _Acc(ref=ref))
            entry.counts.append(ref.entry_count)
            row = _manifest_row(record, ref)
            entry.title = ref.title or _text(row, "title", "name") or entry.title
            entry.description = _text(row, "description", "short_description") or entry.description
            entry.author = _text(row, "creator_name", "owner_handle") or entry.author
            entry.preview = ref.preview or entry.preview

    out = [
        LorebookOut(
            key=key,
            source=a.ref.source,
            id=a.ref.lorebook_id,
            title=a.title,
            description=a.description,
            author=a.author,
            preview=list(a.preview),
            entries_min=min(a.counts),
            entries_max=max(a.counts),
            cards=len(a.counts),
            enabled=key not in disabled,
            lineage_id=(owners or {}).get(key, (None, None))[0],
            lineage_name=(owners or {}).get(key, (None, None))[1],
        )
        for key, a in acc.items()
    ]
    out.sort(key=lambda lb: (-lb.cards, (lb.title or "~").casefold(), lb.key))
    return out


@router.get("/lorebooks", response_model=LorebooksOut, summary="Every lorebook the archive's cards carry")
def list_lorebooks() -> LorebooksOut:
    switches = switches_or_500(with_lineages=True)
    idx = _shared.index()
    nsfw_entries, nsfw_cards = nsfw_reach(idx, switches.disabled)
    return LorebooksOut(
        lorebooks=collect(idx, switches.disabled, switches.owners),
        disabled=len(switches.disabled),
        nsfw_filter=switches.nsfw_filter,
        nsfw_entries=nsfw_entries,
        nsfw_cards=nsfw_cards,
    )


@router.put(
    "/lorebooks/nsfw-filter",
    response_model=NsfwFilterOut,
    summary="Leave entries triggered by sex content out of every downloaded card",
)
def set_nsfw_filter(body: NsfwFilterIn) -> NsfwFilterOut:
    try:
        toggles().set_nsfw_filter(body.enabled)
    except lorebook_toggles.TogglesError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return NsfwFilterOut(enabled=body.enabled)


@router.put(
    "/lorebooks/{source}/{lorebook_id}",
    response_model=LorebookToggleOut,
    summary="Switch a lorebook on or off for every downloaded card",
)
def set_lorebook_enabled(
    source: Literal["jai", "saucepan"], lorebook_id: str, body: LorebookToggleIn
) -> LorebookToggleOut:
    key = lorebook_filter.key_for(source, lorebook_id.strip())
    if not lorebook_id.strip() or len(key) > lorebook_toggles.MAX_KEY_CHARS:
        raise HTTPException(status_code=400, detail=f"not a lorebook id: {lorebook_id!r}")
    try:
        toggles().set_enabled(key, body.enabled)
    except lorebook_toggles.TogglesError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return LorebookToggleOut(key=key, enabled=body.enabled)
