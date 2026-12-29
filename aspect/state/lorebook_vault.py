"""The lorebook vault: uploaded lorebook files, and the lineages they are grouped
into. Lives at `settings.lorebook_vault_dir`.

    lorebook_vault/
      library.json          lineages, versions, files -- the one mutable thing
      files/<sha16>.json    each uploaded file, byte for byte, never rewritten

THE MODEL
  * A **file** is an upload exactly as it arrived, named by the hash of its bytes.
    It is the artifact of record, the way a card's PNG is: everything else here
    can be worked out again from it. The same bytes twice are one file.
  * A **version** is one run of one file's entries: a whole world, one lorebook
    cut out of a multi-book world, or the frozen `originalData` a world was
    edited from (`aspect.cards.st_world.slots`). Immutable once written.
  * A **lineage** -- a "Lorebook" in the UI -- is an ordered list of members,
    oldest first, the last being current. A member is `v:<version id>`, or a
    card lorebook's own key (`jai:<id>`, `saucepan:<id>`, as
    `aspect.cards.lorebook_filter.key_for` writes it), so the books the cards
    already carry belong to lineages the same way uploads do. A version and a
    card key each belong to at most one lineage.
  * `fork_of` names the root lineage a lineage was forked from, flattened as card
    forks are: a fork of a fork names the root, so the relation is one level deep.

IDS ARE MINTED, NEVER DERIVED
Lineage and version ids are random and stored. The shelved lorebook-entity
branch derived its ids from membership, and a merge shifted every id that pointed
at the merged books. Fingerprints (`aspect.cards.lore_print`) are kept on each
version for matching, never used as a key.

A file that exists but cannot be read raises rather than reading as empty: an
empty vault saved over a damaged one would lose every lineage.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import threading
from dataclasses import asdict
from dataclasses import dataclass
from dataclasses import field
from datetime import UTC
from datetime import datetime
from pathlib import Path
from typing import Any

from aspect.cards import edit

logger = logging.getLogger("aspect.state.lorebook_vault")

MAX_LIBRARY_BYTES = 32 * 1024 * 1024
VERSION_PREFIX = "v:"
_CARD_KEY_RE = re.compile(r"^(jai|saucepan):[A-Za-z0-9._-]{1,120}$")
_FILE_RE = re.compile(r"^[0-9a-f]{16}$")

# Every change is a read-modify-write of library.json, from a threadpool.
_lock = threading.Lock()


class VaultError(Exception):
    """The vault could not be read or written."""


class VaultConflict(ValueError):
    """The change asked for does not fit the vault as it stands."""


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def mint(prefix: str) -> str:
    return f"{prefix}{secrets.token_hex(6)}"


def is_card_key(member: str) -> bool:
    return bool(_CARD_KEY_RE.match(member))


@dataclass
class FileRecord:
    filename: str
    name: str
    added_at: str
    file_modified: str | None
    bytes: int


@dataclass
class VersionRecord:
    file: str
    origin: str  # "current" | "original"
    start: int
    count: int
    fingerprint: str
    source_ref: str  # the card lorebook key it was stamped with, "" if none
    source_title: str
    preview: list[str]
    added_at: str


@dataclass
class Lineage:
    id: str
    name: str
    created_at: str
    fork_of: str | None = None
    members: list[str] = field(default_factory=list)


@dataclass
class Library:
    lineages: list[Lineage] = field(default_factory=list)
    versions: dict[str, VersionRecord] = field(default_factory=dict)
    files: dict[str, FileRecord] = field(default_factory=dict)

    def lineage(self, lineage_id: str) -> Lineage:
        for lineage in self.lineages:
            if lineage.id == lineage_id:
                return lineage
        raise KeyError(lineage_id)

    def owner(self, member: str) -> Lineage | None:
        """The lineage holding `member`, if any."""
        for lineage in self.lineages:
            if member in lineage.members:
                return lineage
        return None

    def card_keys(self) -> dict[str, str]:
        """Every card lorebook key a lineage holds -> that lineage's id."""
        return {m: lin.id for lin in self.lineages for m in lin.members if not m.startswith(VERSION_PREFIX)}


def _parse(blob: Any, path: Path) -> Library:
    if not isinstance(blob, dict):
        raise VaultError(f"{path} is not a JSON object")
    try:
        return Library(
            lineages=[Lineage(**row) for row in blob.get("lineages", [])],
            versions={k: VersionRecord(**v) for k, v in blob.get("versions", {}).items()},
            files={k: FileRecord(**v) for k, v in blob.get("files", {}).items()},
        )
    except (TypeError, AttributeError) as exc:
        raise VaultError(f"{path} does not have the vault's shape: {exc}") from exc


class LorebookVault:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.library_path = root / "library.json"
        self.files_dir = root / "files"

    # -- reading -------------------------------------------------------------

    def load(self) -> Library:
        if not self.library_path.is_file():
            return Library()
        try:
            raw = self.library_path.read_bytes()
        except OSError as exc:
            raise VaultError(f"could not read {self.library_path}: {exc}") from exc
        if len(raw) > MAX_LIBRARY_BYTES:
            raise VaultError(f"{self.library_path} is {len(raw)} bytes, over the ceiling")
        try:
            blob = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise VaultError(f"{self.library_path} is not valid JSON: {exc}") from exc
        return _parse(blob, self.library_path)

    def file_path(self, file_id: str) -> Path:
        if not _FILE_RE.match(file_id):
            raise KeyError(file_id)
        return self.files_dir / f"{file_id}.json"

    def read_file(self, file_id: str) -> bytes:
        try:
            return self.file_path(file_id).read_bytes()
        except OSError as exc:
            raise VaultError(f"could not read vault file {file_id}: {exc}") from exc

    # -- writing -------------------------------------------------------------

    def _save(self, library: Library) -> None:
        blob = {
            "lineages": [asdict(lin) for lin in library.lineages],
            "versions": {k: asdict(v) for k, v in library.versions.items()},
            "files": {k: asdict(v) for k, v in library.files.items()},
        }
        try:
            edit.write_atomic(self.library_path, json.dumps(blob, indent=2, ensure_ascii=False).encode("utf-8"))
        except OSError as exc:
            raise VaultError(f"could not write {self.library_path}: {exc}") from exc

    def store_file(self, file_id: str, raw: bytes) -> None:
        path = self.file_path(file_id)
        if path.is_file():
            return
        try:
            edit.write_atomic(path, raw)
        except OSError as exc:
            raise VaultError(f"could not write vault file {file_id}: {exc}") from exc

    def change(self, apply: Any) -> Any:
        """Run `apply(library)` under the lock and save what it leaves. Whatever
        `apply` returns is handed back; if it raises, nothing is saved."""
        with _lock:
            library = self.load()
            result = apply(library)
            binned = _release_orphans(library)
            self._save(library)
            # After the save, so a failed save never leaves the library naming a
            # file that has already gone to the bin.
            for file_id in binned:
                path = self.file_path(file_id)
                if path.is_file():
                    try:
                        edit.to_trash(path)
                    except edit.WriteError:
                        logger.warning("could not bin orphaned vault file %s", file_id, exc_info=True)
            return result


def _release_orphans(library: Library) -> list[str]:
    """Drop versions no lineage holds, and the files no version comes from any
    more; returns those files' ids so the caller can bin them. Binned, never
    unlinked: a deleted upload stays recoverable."""
    held = {m[len(VERSION_PREFIX) :] for lin in library.lineages for m in lin.members}
    for version_id in [v for v in library.versions if v not in held]:
        del library.versions[version_id]
    used = {v.file for v in library.versions.values()}
    orphans = [f for f in library.files if f not in used]
    for file_id in orphans:
        del library.files[file_id]
    return orphans


# ---------------------------------------------------------------------------
# Operations on a loaded library -- pure, so they test without a disk
# ---------------------------------------------------------------------------


def new_lineage(library: Library, name: str) -> Lineage:
    lineage = Lineage(id=mint("lb-"), name=name.strip() or "Untitled lorebook", created_at=now())
    library.lineages.append(lineage)
    return lineage


def add_member(library: Library, lineage: Lineage, member: str, *, first: bool = False) -> None:
    """Put `member` into `lineage`, taking it out of whichever lineage held it."""
    current = library.owner(member)
    if current is lineage:
        return
    if current is not None:
        current.members.remove(member)
    if first:
        lineage.members.insert(0, member)
    else:
        lineage.members.append(member)


def remove_member(lineage: Lineage, member: str) -> None:
    if member not in lineage.members:
        raise KeyError(member)
    lineage.members.remove(member)


def reorder(lineage: Lineage, members: list[str]) -> None:
    if sorted(members) != sorted(lineage.members) or len(set(members)) != len(members):
        raise VaultConflict("a reorder has to name exactly the lineage's current members")
    lineage.members = list(members)


def set_fork_of(library: Library, lineage: Lineage, parent_id: str | None) -> None:
    """Mark `lineage` a fork of `parent_id` (flattened to its root), or not a
    fork at all with None. Forks of `lineage` follow it to the new root, so the
    relation stays one level deep."""
    if not parent_id:
        lineage.fork_of = None
        return
    parent = library.lineage(parent_id)
    root = parent.fork_of or parent.id
    if root == lineage.id:
        raise VaultConflict("a lorebook cannot be a fork of itself")
    lineage.fork_of = root
    for other in library.lineages:
        if other.fork_of == lineage.id:
            other.fork_of = root


def delete_lineage(library: Library, lineage: Lineage) -> None:
    """Remove a lineage. Its versions go with it (their files to the bin, by
    `_release_orphans`); its card lorebooks are only let go of; its forks stop
    being forks."""
    library.lineages.remove(lineage)
    for other in library.lineages:
        if other.fork_of == lineage.id:
            other.fork_of = None
