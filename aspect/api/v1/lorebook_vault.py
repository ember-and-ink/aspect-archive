"""`/api/v1/lorebook-vault` -- lorebooks uploaded as SillyTavern World Info files,
grouped into lineages ("Lorebooks" in the UI) with the books the cards carry.

An upload is two calls. `POST .../preview` reads the file and says what it holds
-- one lorebook, or several cut out of a multi-book card's world, each with the
versions it brings (the frozen original an edited world started from, then the
world as it is) and the lineage it most likely belongs to. `POST .../import`
takes the same file back with a plan, one entry per lorebook, and stores it.
Nothing is written by a preview.

WHAT "BELONGS TO" MEANS
A lorebook is matched by content first (`aspect.cards.lore_print`), then by the
JanitorAI id a card stamped on it (`jai_sources`). Provenance alone misleads: most
of a real ST install is card books, and a fork keeps its parent's stamp. A
version whose content its lineage already holds -- as a stored version, or as a
card lorebook in it -- is not stored a second time.

Uploaded files are kept byte for byte and downloadable as they came
(`GET .../files/{file}`). Nothing here touches a card. A lineage's switch
(`PUT .../lineages/{id}/enabled`) leaves every card lorebook it holds out of
downloads; `aspect.api.v1.lorebooks.effective_switches` is where that is applied.
"""

from __future__ import annotations

import hashlib
import logging
from collections import defaultdict
from dataclasses import dataclass
from dataclasses import field
from datetime import UTC
from datetime import datetime

from fastapi import APIRouter
from fastapi import File
from fastapi import Form
from fastapi import HTTPException
from fastapi import Response
from fastapi import UploadFile
from pydantic import TypeAdapter
from pydantic import ValidationError

from aspect.api.schemas import LorebookOut
from aspect.api.schemas import VaultCardMatchOut
from aspect.api.schemas import VaultImportOut
from aspect.api.schemas import VaultLineageIn
from aspect.api.schemas import VaultLineageOut
from aspect.api.schemas import VaultLineagePatchIn
from aspect.api.schemas import VaultLineageToggleIn
from aspect.api.schemas import VaultMemberOut
from aspect.api.schemas import VaultOut
from aspect.api.schemas import VaultPartOut
from aspect.api.schemas import VaultPreviewOut
from aspect.api.schemas import VaultSlotOut
from aspect.api.schemas import VaultSlotPlanIn
from aspect.api.schemas import VaultSuggestionOut
from aspect.api.v1 import _shared
from aspect.api.v1 import lorebooks as v1_lorebooks
from aspect.archive import catalog
from aspect.cards import lorebook_filter
from aspect.cards import st_world
from aspect.config import settings
from aspect.state import lorebook_toggles
from aspect.state import lorebook_vault as vault_state
from aspect.state.lorebook_vault import VERSION_PREFIX

router = APIRouter(prefix="/lorebook-vault")
logger = logging.getLogger("aspect.api.v1.lorebook_vault")

_PLAN = TypeAdapter(list[VaultSlotPlanIn])
MAX_MATCH_ROWS = 5


def vault() -> vault_state.LorebookVault:
    """Built per call so tests that repoint `settings.lorebook_vault_dir` are honoured."""
    return vault_state.LorebookVault(settings.lorebook_vault_dir)


def _load() -> vault_state.Library:
    try:
        return vault().load()
    except vault_state.VaultError as exc:
        raise HTTPException(status_code=500, detail=f"lorebook vault unreadable: {exc}") from exc


def _change(apply):  # noqa: ANN001, ANN202 -- a thin pass-through
    try:
        return vault().change(apply)
    except vault_state.VaultError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except vault_state.VaultConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"not in the vault: {exc.args[0]}") from exc


# ---------------------------------------------------------------------------
# What the cards carry, by fingerprint
# ---------------------------------------------------------------------------


@dataclass
class CardPrints:
    """The archive's card lorebooks, looked up by what their entries say."""

    runs: dict[str, dict[str, list[str]]] = field(default_factory=dict)  # print -> card key -> filenames
    books: dict[str, list[catalog.CardSummary]] = field(default_factory=dict)  # print -> cards (whole book)
    key_prints: dict[str, set[str]] = field(default_factory=dict)  # card key -> every print it has had
    keys: set[str] = field(default_factory=set)
    key_cards: dict[str, set[str]] = field(default_factory=dict)  # card key -> filenames carrying it
    rows: dict[str, LorebookOut] = field(default_factory=dict)  # card key -> its /lorebooks row
    switches: v1_lorebooks.LoreSwitches | None = None

    @classmethod
    def build(cls, idx: catalog.ArchiveIndex, switches: v1_lorebooks.LoreSwitches | None = None) -> CardPrints:
        """`switches` as the caller read them; without, they are read here and
        an unreadable switch file reads as nothing switched off -- an upload's
        preview and import do not depend on them."""
        out = cls()
        runs: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        books: dict[str, list[catalog.CardSummary]] = defaultdict(list)
        key_prints: dict[str, set[str]] = defaultdict(set)
        key_cards: dict[str, set[str]] = defaultdict(set)
        for record in idx.cards():
            if record.book_print:
                books[record.book_print].append(record)
            for ref, fp in zip(record.lorebooks, record.lore_prints, strict=False):
                runs[fp][ref.key].append(record.filename)
                key_prints[ref.key].add(fp)
                key_cards[ref.key].add(record.filename)
        out.runs = {fp: dict(by_key) for fp, by_key in runs.items()}
        out.books = dict(books)
        out.key_prints = dict(key_prints)
        out.keys = set(key_prints)
        out.key_cards = dict(key_cards)
        if switches is None:
            try:
                switches = v1_lorebooks.effective_switches(with_lineages=True)
            except v1_lorebooks.SwitchesError:
                logger.warning("lorebook switches unreadable; the vault shows everything on", exc_info=True)
        out.switches = switches
        disabled = switches.disabled if switches else frozenset()
        out.rows = {row.key: row for row in v1_lorebooks.collect(idx, disabled)}
        return out

    def lineage_enabled(self, lineage_id: str) -> bool:
        return self.switches.lineage_enabled(lineage_id) if self.switches else True

    def matches(self, fingerprint: str) -> list[VaultCardMatchOut]:
        found: list[VaultCardMatchOut] = []
        covered: set[str] = set()
        for key, filenames in sorted(self.runs.get(fingerprint, {}).items(), key=lambda kv: -len(kv[1])):
            row = self.rows.get(key)
            found.append(
                VaultCardMatchOut(
                    key=key, title=row.title if row else "", cards=len(filenames), example=sorted(filenames)[0]
                )
            )
            covered.update(filenames)
        whole = [r for r in self.books.get(fingerprint, []) if r.filename not in covered]
        if whole:
            found.append(
                VaultCardMatchOut(
                    key="", title=whole[0].name, cards=len(whole), example=sorted(r.filename for r in whole)[0]
                )
            )
        return found[:MAX_MATCH_ROWS]

    def resolve(self, source_id: str) -> str:
        """The card key a `jai_sources` id stands for. saucepan books stamp the
        same record as JanitorAI ones, so the archive says which namespace it is
        in; one it has never seen is taken as JanitorAI's."""
        if not source_id:
            return ""
        saucepan = lorebook_filter.key_for(lorebook_filter.SAUCEPAN, source_id)
        return saucepan if saucepan in self.keys else lorebook_filter.key_for(lorebook_filter.JAI, source_id)


# ---------------------------------------------------------------------------
# Reading the vault
# ---------------------------------------------------------------------------


def _member_out(library: vault_state.Library, member: str, prints: CardPrints) -> VaultMemberOut:
    if member.startswith(VERSION_PREFIX):
        version = library.versions.get(member[len(VERSION_PREFIX) :])
        if version is None:
            return VaultMemberOut(
                member=member, kind="version", title="(missing version)", entry_count=0, entries_min=0, preview=[]
            )
        record = library.files.get(version.file)
        return VaultMemberOut(
            member=member,
            kind="version",
            title=record.name if record else "",
            entry_count=version.count,
            entries_min=version.count,
            preview=version.preview,
            file=version.file,
            filename=record.filename if record else "",
            origin="original" if version.origin == "original" else "current",
            added_at=version.added_at,
            fingerprint=version.fingerprint,
            source_ref=version.source_ref,
            source_title=version.source_title,
            same_as=prints.matches(version.fingerprint),
        )
    row = prints.rows.get(member)
    return VaultMemberOut(
        member=member,
        kind="card",
        title=(row.title if row else "") or member,
        entry_count=row.entries_max if row else 0,
        entries_min=row.entries_min if row else 0,
        preview=row.preview if row else [],
        cards=row.cards if row else 0,
        enabled=row.enabled if row else True,
    )


def _lineage_out(library: vault_state.Library, lineage: vault_state.Lineage, prints: CardPrints) -> VaultLineageOut:
    return VaultLineageOut(
        id=lineage.id,
        name=lineage.name,
        created_at=lineage.created_at,
        fork_of=lineage.fork_of,
        enabled=prints.lineage_enabled(lineage.id),
        cards=len(set().union(*(prints.key_cards.get(m, set()) for m in lineage.members))),
        members=[_member_out(library, m, prints) for m in lineage.members],
    )


@router.get("", response_model=VaultOut, summary="Every lorebook in the vault, with its versions")
def list_vault() -> VaultOut:
    library = _load()
    prints = CardPrints.build(_shared.index(), v1_lorebooks.switches_or_500(with_lineages=True))
    lineages = sorted(library.lineages, key=lambda lin: lin.name.casefold())
    return VaultOut(lineages=[_lineage_out(library, lin, prints) for lin in lineages])


# ---------------------------------------------------------------------------
# Uploading
# ---------------------------------------------------------------------------


@dataclass
class _Reading:
    raw: bytes
    file_id: str
    world: st_world.World
    slots: list[st_world.Slot]


def _read(file: UploadFile) -> _Reading:
    raw = file.file.read(st_world.MAX_BYTES + 1)
    if not raw:
        raise HTTPException(status_code=422, detail="the uploaded file is empty")
    try:
        world = st_world.parse(raw, file.filename or "")
    except st_world.WorldError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _Reading(raw, hashlib.sha256(raw).hexdigest()[:16], world, st_world.slots(world))


def _slot_name(reading: _Reading, slot: st_world.Slot) -> str:
    # A lorebook cut out of a multi-book world is named for itself; a world that
    # is one lorebook goes by the world's name -- the name it had in ST.
    if len(reading.slots) > 1 and slot.source_title:
        return slot.source_title
    return reading.world.name


def _version_owner(library: vault_state.Library, fingerprint: str) -> vault_state.Lineage | None:
    for lineage in library.lineages:
        for member in lineage.members:
            version = library.versions.get(member[len(VERSION_PREFIX) :]) if member.startswith(VERSION_PREFIX) else None
            if version is not None and version.fingerprint == fingerprint:
                return lineage
    return None


def _slot_ref(slot: st_world.Slot, prints: CardPrints) -> str:
    """The card lorebook a slot stands for: the one it is stamped with, else the
    one whose content its newest version matches exactly."""
    if slot.source_id:
        return prints.resolve(slot.source_id)
    for part in reversed(slot.parts):
        keys = prints.runs.get(part.fingerprint)
        if keys:
            return max(keys, key=lambda k: len(keys[k]))
    return ""


def _suggest(
    library: vault_state.Library, reading: _Reading, slot: st_world.Slot, ref: str, prints: CardPrints
) -> VaultSuggestionOut:
    name = _slot_name(reading, slot)
    owners = library.card_keys()
    for part in reversed(slot.parts):
        lineage = _version_owner(library, part.fingerprint)
        if lineage:
            return VaultSuggestionOut(target=lineage.id, name=name, reason=f"“{lineage.name}” already holds this text")
    if ref and ref in owners:
        lineage = library.lineage(owners[ref])
        what = "is stamped with" if slot.source_id else "matches"
        return VaultSuggestionOut(target=lineage.id, name=name, reason=f"{what} {ref}, which is in “{lineage.name}”")
    for part in reversed(slot.parts):
        for key in prints.runs.get(part.fingerprint, {}):
            if key in owners:
                lineage = library.lineage(owners[key])
                return VaultSuggestionOut(target=lineage.id, name=name, reason=f"matches {key} in “{lineage.name}”")
    return VaultSuggestionOut(target="new", name=name, reason="nothing in the vault matches")


@router.post("/preview", response_model=VaultPreviewOut, summary="Read a lorebook file and say what it holds")
def preview_upload(file: UploadFile = File(description="A SillyTavern World Info export (.json).")) -> VaultPreviewOut:
    reading = _read(file)
    library = _load()
    prints = CardPrints.build(_shared.index())
    slots: list[VaultSlotOut] = []
    for slot in reading.slots:
        ref = _slot_ref(slot, prints)
        parts = []
        for part in slot.parts:
            owner = _version_owner(library, part.fingerprint)
            parts.append(
                VaultPartOut(
                    origin=part.origin,
                    entry_count=part.count,
                    fingerprint=part.fingerprint,
                    preview=st_world.preview(st_world.part_entries(reading.world, part)),
                    same_as=prints.matches(part.fingerprint),
                    in_vault=owner.id if owner else None,
                )
            )
        row = prints.rows.get(ref)
        slots.append(
            VaultSlotOut(
                source_ref=ref,
                source_title=slot.source_title or (row.title if row else ""),
                parts=parts,
                suggestion=_suggest(library, reading, slot, ref, prints),
            )
        )
    return VaultPreviewOut(
        file=reading.file_id,
        filename=file.filename or "",
        name=reading.world.name,
        format=reading.world.format,
        edited=reading.world.edited,
        entry_count=len(reading.world.entries),
        duplicate=reading.file_id in library.files,
        slots=slots,
    )


def _iso_from_ms(value: str | None) -> str | None:
    """The browser's `File.lastModified` (ms since the epoch), as an ISO time.
    Kept as a hint only: a downloaded file's mtime is when it was downloaded."""
    if not value:
        return None
    try:
        return datetime.fromtimestamp(int(value) / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, OverflowError, OSError):
        return None


@router.post("/import", response_model=VaultImportOut, summary="Store a lorebook file, as a preview's plan says")
def import_upload(
    file: UploadFile = File(description="The same file the preview read."),
    plan: str = Form(description="JSON: one `VaultSlotPlanIn` per slot the preview returned, in order."),
    file_modified: str | None = Form(None, description="The file's `lastModified`, in ms since the epoch."),
) -> VaultImportOut:
    reading = _read(file)
    try:
        steps = _PLAN.validate_json(plan)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=f"not a plan: {exc}") from exc
    if len(steps) != len(reading.slots):
        raise HTTPException(
            status_code=422, detail=f"the plan has {len(steps)} entries; the file holds {len(reading.slots)} lorebooks"
        )
    if reading.file_id in _load().files:
        return VaultImportOut(file=reading.file_id, duplicate=True, created=0, unchanged=0, lineages=[])

    prints = CardPrints.build(_shared.index())
    stamp = vault_state.now()
    try:
        vault().store_file(reading.file_id, reading.raw)
    except vault_state.VaultError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    def apply(library: vault_state.Library) -> VaultImportOut:
        library.files[reading.file_id] = vault_state.FileRecord(
            filename=file.filename or "",
            name=reading.world.name,
            added_at=stamp,
            file_modified=_iso_from_ms(file_modified),
            bytes=len(reading.raw),
        )
        created = unchanged = 0
        touched: list[str] = []
        for slot, step in zip(reading.slots, steps, strict=True):
            if step.skip:
                continue
            if step.target == "new":
                lineage = vault_state.new_lineage(library, step.name or _slot_name(reading, slot))
            else:
                lineage = library.lineage(step.target)
            ref = _slot_ref(slot, prints)
            if step.link and ref and library.owner(ref) is None:
                vault_state.add_member(library, lineage, ref, first=True)
            held = {
                library.versions[m[len(VERSION_PREFIX) :]].fingerprint
                for m in lineage.members
                if m.startswith(VERSION_PREFIX) and m[len(VERSION_PREFIX) :] in library.versions
            }
            for member in lineage.members:
                held |= prints.key_prints.get(member, set())
            for part in slot.parts:
                if part.fingerprint in held:
                    unchanged += 1
                    continue
                version_id = vault_state.mint("")
                library.versions[version_id] = vault_state.VersionRecord(
                    file=reading.file_id,
                    origin=part.origin,
                    start=part.start,
                    count=part.count,
                    fingerprint=part.fingerprint,
                    source_ref=prints.resolve(slot.source_id),
                    source_title=slot.source_title,
                    preview=st_world.preview(st_world.part_entries(reading.world, part)),
                    added_at=stamp,
                )
                lineage.members.append(VERSION_PREFIX + version_id)
                held.add(part.fingerprint)
                created += 1
            if lineage.id not in touched:
                touched.append(lineage.id)
        return VaultImportOut(
            file=reading.file_id, duplicate=False, created=created, unchanged=unchanged, lineages=touched
        )

    result = _change(apply)
    logger.info(
        "lorebook vault: %s -> %d version(s) stored, %d already held", file.filename, result.created, result.unchanged
    )
    return result


@router.get("/files/{file_id}", summary="An uploaded lorebook file, byte for byte")
def download_file(file_id: str) -> Response:
    library = _load()
    record = library.files.get(file_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"no such file: {file_id}")
    try:
        raw = vault().read_file(file_id)
    except vault_state.VaultError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    filename = record.filename or f"{record.name or file_id}.json"
    return Response(
        content=raw,
        media_type="application/json",
        headers={"Content-Disposition": _shared.content_disposition(filename)},
    )


# ---------------------------------------------------------------------------
# Editing lineages
# ---------------------------------------------------------------------------


def _respond(lineage_id: str) -> VaultLineageOut:
    library = _load()
    try:
        lineage = library.lineage(lineage_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"no such lorebook: {lineage_id}") from exc
    prints = CardPrints.build(_shared.index(), v1_lorebooks.switches_or_500(with_lineages=True))
    return _lineage_out(library, lineage, prints)


def _check_member(library: vault_state.Library, member: str) -> None:
    if member.startswith(VERSION_PREFIX):
        if member[len(VERSION_PREFIX) :] not in library.versions:
            raise KeyError(member)
    elif not vault_state.is_card_key(member):
        raise vault_state.VaultConflict(f"not a version or a card lorebook key: {member!r}")


@router.post("/lineages", response_model=VaultLineageOut, summary="Start a lorebook, empty or with members")
def create_lineage(body: VaultLineageIn) -> VaultLineageOut:
    def apply(library: vault_state.Library) -> str:
        lineage = vault_state.new_lineage(library, body.name)
        for member in body.members:
            _check_member(library, member)
            vault_state.add_member(library, lineage, member)
        return lineage.id

    return _respond(_change(apply))


@router.put(
    "/lineages/{lineage_id}/enabled",
    response_model=VaultLineageOut,
    summary="Switch a lorebook, and every card lorebook it holds, on or off for downloads",
)
def set_lineage_enabled(lineage_id: str, body: VaultLineageToggleIn) -> VaultLineageOut:
    """Off: the lineage's own switch goes off, and with it every card lorebook
    it holds -- now, and any moved into it later. On: the lineage's switch and
    each of its card lorebooks' own switches go back on, so "on" means every
    copy of the book is in downloads again. A fork is its own lineage and keeps
    its own switch."""
    library = _load()
    try:
        lineage = library.lineage(lineage_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"no such lorebook: {lineage_id}") from exc
    key = lorebook_toggles.lineage_key(lineage.id)
    try:
        if body.enabled:
            cards = {m for m in lineage.members if not m.startswith(VERSION_PREFIX)}
            v1_lorebooks.toggles().update(enable={key, *cards})
        else:
            v1_lorebooks.toggles().update(disable={key})
    except lorebook_toggles.TogglesError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return _respond(lineage_id)


@router.patch("/lineages/{lineage_id}", response_model=VaultLineageOut, summary="Rename, reorder, or mark a fork")
def patch_lineage(lineage_id: str, body: VaultLineagePatchIn) -> VaultLineageOut:
    def apply(library: vault_state.Library) -> None:
        lineage = library.lineage(lineage_id)
        if body.name is not None:
            lineage.name = body.name.strip()
        if "fork_of" in body.model_fields_set:
            vault_state.set_fork_of(library, lineage, body.fork_of)
        if body.members is not None:
            vault_state.reorder(lineage, body.members)

    _change(apply)
    return _respond(lineage_id)


@router.put(
    "/lineages/{lineage_id}/members/{member}",
    response_model=VaultLineageOut,
    summary="Move a version or card lorebook into this lorebook, as its newest member",
)
def put_member(lineage_id: str, member: str) -> VaultLineageOut:
    def apply(library: vault_state.Library) -> None:
        lineage = library.lineage(lineage_id)
        _check_member(library, member)
        vault_state.add_member(library, lineage, member)

    _change(apply)
    return _respond(lineage_id)


@router.delete(
    "/lineages/{lineage_id}/members/{member}",
    response_model=VaultLineageOut,
    summary="Take a member out: a version is deleted (its file binned once unused), a card lorebook let go",
)
def delete_member(lineage_id: str, member: str) -> VaultLineageOut:
    _change(lambda library: vault_state.remove_member(library.lineage(lineage_id), member))
    return _respond(lineage_id)


@router.delete("/lineages/{lineage_id}", status_code=204, summary="Delete a lorebook and its stored versions")
def delete_lineage(lineage_id: str) -> Response:
    _change(lambda library: vault_state.delete_lineage(library, library.lineage(lineage_id)))
    # Its switch goes with it. The card lorebooks it held keep their own.
    try:
        v1_lorebooks.toggles().update(enable={lorebook_toggles.lineage_key(lineage_id)})
    except lorebook_toggles.TogglesError:
        logger.warning("could not clear the switch of deleted lineage %s", lineage_id, exc_info=True)
    return Response(status_code=204)
