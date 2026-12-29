"""`aspect.state.lorebook_vault` -- lineages, versions and files on disk."""

from __future__ import annotations

from pathlib import Path

import pytest

from aspect.config import settings
from aspect.state import lorebook_vault as vs


def _version(file_id: str = "0123456789abcdef") -> vs.VersionRecord:
    return vs.VersionRecord(
        file=file_id,
        origin="current",
        start=0,
        count=3,
        fingerprint="f" * 16,
        source_ref="",
        source_title="",
        preview=["One"],
        added_at=vs.now(),
    )


def test_a_missing_library_is_an_empty_vault(tmp_path: Path):
    assert vs.LorebookVault(tmp_path).load() == vs.Library()


def test_a_damaged_library_raises_rather_than_reading_as_empty(tmp_path: Path):
    (tmp_path / "library.json").write_text("{not json")
    with pytest.raises(vs.VaultError):
        vs.LorebookVault(tmp_path).load()


def test_changes_round_trip_through_the_file(tmp_path: Path):
    store = vs.LorebookVault(tmp_path)

    def apply(library: vs.Library) -> str:
        lineage = vs.new_lineage(library, "Hogwarts")
        vs.add_member(library, lineage, "jai:36b5d9c1")
        return lineage.id

    lineage_id = store.change(apply)
    library = store.load()
    assert library.lineage(lineage_id).members == ["jai:36b5d9c1"]
    assert library.owner("jai:36b5d9c1") is not None
    assert library.card_keys() == {"jai:36b5d9c1": lineage_id}


def test_a_member_belongs_to_one_lineage_at_a_time():
    library = vs.Library()
    first, second = vs.new_lineage(library, "A"), vs.new_lineage(library, "B")
    vs.add_member(library, first, "jai:x")
    vs.add_member(library, second, "jai:x")
    assert (first.members, second.members) == ([], ["jai:x"])


def test_reorder_has_to_name_exactly_the_members():
    library = vs.Library()
    lineage = vs.new_lineage(library, "A")
    lineage.members = ["v:a", "v:b"]
    vs.reorder(lineage, ["v:b", "v:a"])
    assert lineage.members == ["v:b", "v:a"]
    with pytest.raises(vs.VaultConflict):
        vs.reorder(lineage, ["v:b"])
    with pytest.raises(vs.VaultConflict):
        vs.reorder(lineage, ["v:b", "v:b"])


def test_forks_flatten_to_the_root():
    library = vs.Library()
    root, fork, grandchild = (vs.new_lineage(library, n) for n in ("Hogwarts", "Hogwarts 1994", "1994 again"))
    vs.set_fork_of(library, fork, root.id)
    vs.set_fork_of(library, grandchild, fork.id)
    assert grandchild.fork_of == root.id
    with pytest.raises(vs.VaultConflict):
        vs.set_fork_of(library, root, fork.id)  # its root is `root` itself
    vs.set_fork_of(library, fork, None)
    assert fork.fork_of is None


def test_making_a_root_into_a_fork_takes_its_forks_along():
    library = vs.Library()
    a, b, c = (vs.new_lineage(library, n) for n in "ABC")
    vs.set_fork_of(library, b, a.id)
    vs.set_fork_of(library, a, c.id)
    assert (a.fork_of, b.fork_of) == (c.id, c.id)


def test_deleting_a_lineage_releases_its_forks():
    library = vs.Library()
    root, fork = vs.new_lineage(library, "A"), vs.new_lineage(library, "B")
    vs.set_fork_of(library, fork, root.id)
    vs.delete_lineage(library, root)
    assert fork.fork_of is None


def test_a_version_no_lineage_holds_goes_and_its_file_is_binned(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "trash_dir", tmp_path / "trash")
    store = vs.LorebookVault(tmp_path / "vault")
    store.store_file("0123456789abcdef", b'{"entries": {}}')

    def add(library: vs.Library) -> str:
        library.files["0123456789abcdef"] = vs.FileRecord("x.json", "x", vs.now(), None, 15)
        library.versions["v1"] = _version()
        lineage = vs.new_lineage(library, "X")
        lineage.members.append("v:v1")
        return lineage.id

    lineage_id = store.change(add)
    assert store.file_path("0123456789abcdef").is_file()

    store.change(lambda library: vs.remove_member(library.lineage(lineage_id), "v:v1"))
    library = store.load()
    assert library.versions == {}
    assert library.files == {}
    assert not store.file_path("0123456789abcdef").exists()
    assert [p.name for p in (tmp_path / "trash").rglob("*.json")] == ["0123456789abcdef.json"]


def test_a_failed_change_saves_nothing(tmp_path: Path):
    store = vs.LorebookVault(tmp_path)
    store.change(lambda library: vs.new_lineage(library, "Kept"))

    def boom(library: vs.Library) -> None:
        vs.new_lineage(library, "Lost")
        raise vs.VaultConflict("no")

    with pytest.raises(vs.VaultConflict):
        store.change(boom)
    assert [lin.name for lin in store.load().lineages] == ["Kept"]


def test_file_ids_are_checked_before_they_reach_a_path(tmp_path: Path):
    with pytest.raises(KeyError):
        vs.LorebookVault(tmp_path).file_path("../../etc/passwd")
