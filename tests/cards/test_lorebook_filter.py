"""`aspect.cards.lorebook_filter` -- cutting one lorebook's entries back out of a
card's folded book.

The fixture book is shaped on a real card, `Viola_04c80d79.png` from the
production archive (2026-12-10): JanitorAI lorebooks folded in build order, each
recorded in `jai_sources` as `{id, title, depth, entry_count}`, each entry's
comment prefixed `[<title>]`. Real ids and titles; the entries are cut down to a
few per book and their prose replaced. The filter was also run against all 397
`jai_sources` cards in that archive (every single-book cut, plus cutting all of
them), which is what the positional rule below rests on.
"""

from __future__ import annotations

from typing import Any

from aspect.cards import lorebook_filter as lf
from aspect.cards import pngtools
from tests.conftest import card_png
from tests.conftest import jai_extensions

NORTHLAKE = "b83688bd-3748-4e71-ba9b-8301e9e6b5e7"
BELLWEATHER = "e64888f8-215c-488d-808f-8f3365fe1ebd"
INTIMACY = "9a716a49-5e05-4f15-ad0f-c4fa17f1cc17"


def _entry(book: str, name: str) -> dict[str, Any]:
    return {"keys": [name.lower()], "content": f"{name} text.", "comment": f"[{book}] {name}", "name": name}


def viola_book() -> dict[str, Any]:
    entries = (
        [_entry("People of Northlake", n) for n in ("Retsu Shigakage", "Zamiel", "Marieke")]
        + [_entry("Bellweather, Southern Ontario", n) for n in ("Bellweather", "Northlake University")]
        + [
            _entry("Intimacy: Positions, Kinks & Demi-Humans by @l7a", n)
            for n in ("Scene Flow", "Kissing", "Foreplay", "Afterglow", "Tails")
        ]
    )
    return {
        "name": "Viola — JanitorAI lorebooks",
        "scan_depth": 5,
        "extensions": {
            "jai_sources": [
                {"id": NORTHLAKE, "title": "People of Northlake", "depth": 5, "entry_count": 3},
                {"id": BELLWEATHER, "title": "Bellweather, Southern Ontario", "depth": 3, "entry_count": 2},
                {
                    "id": INTIMACY,
                    "title": "Intimacy: Positions, Kinks & Demi-Humans by @l7a",
                    "depth": 3,
                    "entry_count": 5,
                },
            ]
        },
        "entries": entries,
    }


def envelope(png: bytes) -> tuple[dict[str, Any], dict[str, Any]]:
    parsed = pngtools.read_envelope(png)
    assert parsed is not None, "no card in the PNG"
    return parsed


def viola_data(**overrides: Any) -> dict[str, Any]:
    data = {"name": "Viola", "character_book": viola_book(), "extensions": jai_extensions()}
    data.update(overrides)
    return data


def test_refs_tile_the_book_in_order():
    refs = lf.refs(viola_data())
    assert [(r.key, r.start, r.entry_count) for r in refs] == [
        (f"jai:{NORTHLAKE}", 0, 3),
        (f"jai:{BELLWEATHER}", 3, 2),
        (f"jai:{INTIMACY}", 5, 5),
    ]
    # The preview drops the `[title]` prefix and stops at PREVIEW_ENTRIES.
    assert refs[2].preview == ("Scene Flow", "Kissing", "Foreplay", "Afterglow")


def test_refs_namespace_saucepan_cards_apart():
    data = viola_data(extensions=jai_extensions(source_kind="saucepan_core"))
    assert {r.source for r in lf.refs(data)} == {"saucepan"}


def test_counts_that_do_not_tile_mean_no_refs_and_no_cut():
    """A book edited since it was built: position can no longer be trusted."""
    data = viola_data()
    data["character_book"]["entries"].pop()
    assert lf.refs(data) == ()
    assert lf.without(data, {f"jai:{INTIMACY}"}) == (data, 0)


def test_cards_without_sources_have_no_refs():
    assert lf.refs({"name": "x"}) == ()
    assert lf.refs({"character_book": {"entries": [{"content": "a"}]}}) == ()


def test_without_cuts_only_the_disabled_slice():
    data = viola_data()
    out, removed = lf.without(data, {f"jai:{INTIMACY}"})
    assert removed == 5
    assert [e["name"] for e in out["character_book"]["entries"]] == [
        "Retsu Shigakage",
        "Zamiel",
        "Marieke",
        "Bellweather",
        "Northlake University",
    ]
    assert [s["id"] for s in out["character_book"]["extensions"]["jai_sources"]] == [NORTHLAKE, BELLWEATHER]
    # The cut copy can be taken apart the same way again.
    assert [r.key for r in lf.refs(out)] == [f"jai:{NORTHLAKE}", f"jai:{BELLWEATHER}"]
    # The input is not mutated.
    assert len(data["character_book"]["entries"]) == 10


def test_without_recomputes_scan_depth_from_what_is_left():
    out, _ = lf.without(viola_data(), {f"jai:{NORTHLAKE}"})
    assert out["character_book"]["scan_depth"] == 3


def test_without_drops_the_book_when_nothing_is_left():
    keys = {r.key for r in lf.refs(viola_data())}
    out, removed = lf.without(viola_data(), keys)
    assert removed == 10
    assert "character_book" not in out


def test_without_returns_the_same_object_when_nothing_applies():
    data = viola_data()
    assert lf.without(data, {"jai:not-on-this-card"}) == (data, 0)
    assert lf.without(data, {f"saucepan:{INTIMACY}"})[0] is data


def test_filter_png_rewrites_only_the_card_text():
    png = card_png("Viola", character_book=viola_book(), extensions=jai_extensions(), envelope_extra={"fav": True})
    out, removed = lf.filter_png(png, {f"jai:{INTIMACY}"})
    assert removed == 5
    assert pngtools.non_text_chunks(out) == pngtools.non_text_chunks(png)

    outer, data = envelope(out)
    assert len(data["character_book"]["entries"]) == 5
    # The V2 top-level mirror follows `data`, and root-only fields survive.
    assert outer["character_book"] == data["character_book"]
    assert outer["fav"] is True
    # Both spec keys carry the cut card.
    chunks = pngtools.read_text_chunks(out)
    assert chunks["chara"] == chunks["ccv3"]
    # Everything outside the book is the stored card's.
    _, original = envelope(png)
    assert {k: v for k, v in data.items() if k != "character_book"} == {
        k: v for k, v in original.items() if k != "character_book"
    }


def test_filter_png_with_nothing_to_cut_returns_the_same_bytes():
    png = card_png("Viola", character_book=viola_book(), extensions=jai_extensions())
    out, removed = lf.filter_png(png, set())
    assert (out, removed) == (png, 0)
