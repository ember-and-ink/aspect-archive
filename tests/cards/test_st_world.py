"""`aspect.cards.st_world` -- reading SillyTavern World Info exports.

The fixtures are real exports from Matt's ST install (tests/fixtures/st_worlds,
see the fixtures README), and each `*.st_book_entries.json` beside them is what
SillyTavern's own `convertWorldInfoToCharacterBook` produced from that file,
run under node out of the ST source -- ground-truth output, not an assumption.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from aspect.cards import lore_print
from aspect.cards import st_world

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "st_worlds"
WORLDS = ("thea_composite", "creaforial_edited", "icarus_bare")


def _raw(name: str) -> bytes:
    return (FIXTURES / f"{name}.json").read_bytes()


def _blob(name: str) -> dict[str, Any]:
    return json.loads(_raw(name))


def _encode(blob: dict[str, Any]) -> bytes:
    return json.dumps(blob).encode("utf-8")


@pytest.mark.parametrize("name", WORLDS)
def test_conversion_matches_sillytaverns_own_output_field_for_field(name: str):
    expected = json.loads((FIXTURES / f"{name}.st_book_entries.json").read_text())
    world = st_world.parse(_raw(name), f"{name}.json")
    assert len(world.entries) == len(expected)
    for i, (mine, theirs) in enumerate(zip(world.entries, expected, strict=True)):
        assert mine == theirs, f"entry {i} differs from ST's conversion"


def test_entries_come_out_in_uid_order_like_js_object_iteration():
    blob = _blob("icarus_bare")
    # ST iterates integer-like keys numerically, whatever order the file has them in.
    blob["entries"] = dict(reversed(list(blob["entries"].items())))
    uids = [e["id"] for e in st_world.parse(_encode(blob), "x.json").entries]
    assert uids == sorted(uids)
    assert uids[0] == 29  # sparse: Icarus's uids run 29..51


def test_name_is_the_filename_unless_the_world_names_itself():
    assert st_world.parse(_raw("icarus_bare"), "Icarus.json").name == "Icarus"
    blob = _blob("icarus_bare")
    blob["name"] = "Hogwarts 1994"
    assert st_world.parse(_encode(blob), "Icarus.json").name == "Hogwarts 1994"


def test_original_data_name_is_never_the_default():
    # "Creaforial World [Feu]" is the card's book name, not the world's.
    world = st_world.parse(_raw("creaforial_edited"), "Creaforial World.json")
    assert world.name == "Creaforial World"
    assert world.original_name == "Creaforial World [Feu]"


def test_original_data_is_a_frozen_snapshot_and_an_edited_world_says_so():
    world = st_world.parse(_raw("creaforial_edited"), "Creaforial World.json")
    assert world.original is not None
    assert (len(world.original), len(world.entries)) == (11, 10)  # an entry deleted in ST, still in originalData
    assert world.edited


def test_an_unedited_import_is_not_edited():
    world = st_world.parse(_raw("thea_composite"), "Thea.json")
    assert world.original is not None
    assert not world.edited


def test_a_world_with_no_original_is_not_edited():
    assert not st_world.parse(_raw("icarus_bare"), "Icarus.json").edited


# ---------------------------------------------------------------------------
# slots
# ---------------------------------------------------------------------------


def test_a_multi_book_world_is_cut_into_its_books():
    world = st_world.parse(_raw("thea_composite"), "Thea.json")
    slots = st_world.slots(world)
    assert [(s.source_title, s.parts[0].count) for s in slots] == [
        ("Naidelyn - The World", 6),
        ("Naidelyn - Central Continent", 7),
        ("Naidelyn - Religion", 8),
        ("Naidelyn - Species", 8),
        ("Naidelyn - International Entities", 4),
    ]
    assert all(len(s.parts) == 1 and s.parts[0].origin == "current" for s in slots)
    assert [s.source_id for s in slots] == [row.id for row in world.sources]
    # The runs are the book's own, by position.
    starts = [s.parts[0].start for s in slots]
    assert starts == [0, 6, 13, 21, 29]


def test_an_edited_world_brings_its_original_as_the_earlier_version():
    world = st_world.parse(_raw("creaforial_edited"), "Creaforial World.json")
    (slot,) = st_world.slots(world)
    assert slot.source_id == ""
    assert [(p.origin, p.count) for p in slot.parts] == [("original", 11), ("current", 10)]
    assert slot.parts[0].fingerprint == lore_print.fingerprint(world.original or ())


def test_a_bare_world_is_one_book():
    (slot,) = st_world.slots(st_world.parse(_raw("icarus_bare"), "Icarus.json"))
    assert slot.source_id == ""
    assert [(p.origin, p.count) for p in slot.parts] == [("current", 15)]


def test_a_single_stamp_names_the_book_even_when_its_count_went_stale():
    # The Hogwarts case: a book edited from 46 entries to 109 kept its stamp.
    blob = _blob("thea_composite")
    first = blob["originalData"]["extensions"]["jai_sources"][0]
    blob["originalData"]["extensions"]["jai_sources"] = [first]  # one source, count 6, book of 33
    (slot,) = st_world.slots(st_world.parse(_encode(blob), "Thea.json"))
    assert slot.source_id == first["id"]
    assert [(p.origin, p.count) for p in slot.parts] == [("current", 33)]


def test_an_edited_multi_book_world_that_no_longer_tiles_keeps_its_original_books():
    blob = _blob("thea_composite")
    last = max(blob["entries"], key=int)
    del blob["entries"][last]  # 32 entries now; the record says 33
    slots = st_world.slots(st_world.parse(_encode(blob), "Thea.json"))
    assert [(s.source_title, [(p.origin, p.count) for p in s.parts]) for s in slots] == [
        ("Naidelyn - The World", [("original", 6)]),
        ("Naidelyn - Central Continent", [("original", 7)]),
        ("Naidelyn - Religion", [("original", 8)]),
        ("Naidelyn - Species", [("original", 8)]),
        ("Naidelyn - International Entities", [("original", 4)]),
        ("", [("current", 32)]),
    ]


def test_an_edited_multi_book_world_that_still_tiles_pairs_each_book_with_its_original():
    blob = _blob("thea_composite")
    entry = blob["entries"]["0"]
    entry["content"] = entry["content"] + " Rewritten in SillyTavern."
    slots = st_world.slots(st_world.parse(_encode(blob), "Thea.json"))
    assert [p.origin for p in slots[0].parts] == ["original", "current"]
    # Only the book that changed gets a second version.
    assert all([p.origin for p in s.parts] == ["current"] for s in slots[1:])


def test_a_plain_v2_book_is_read_as_it_is():
    book = copy.deepcopy(_blob("thea_composite")["originalData"])
    world = st_world.parse(_encode(book), "Thea book.json")
    assert world.format == "v2_book"
    assert world.name == "Thea — JanitorAI lorebooks"
    assert len(st_world.slots(world)) == 5


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b"{not json", "not valid JSON"),
        (b"[1, 2]", "not a JSON object"),
        (b'{"name": "x"}', "no `entries`"),
        (b'{"entries": {}}', "no entries"),
    ],
)
def test_what_is_not_a_lorebook_is_refused(raw: bytes, message: str):
    with pytest.raises(st_world.WorldError, match=message):
        st_world.parse(raw, "x.json")
