"""`aspect.cards.nsfw_entries` -- flagging sex-content entries by trigger words.

Every key list here is copied from an entry in the production archive (Matt's
pull of 2026-12-10), named by its card; long ones are trimmed, never added to.
The negatives are the false positives that shaped the list: words that look
explicit but key real lore.
"""

from __future__ import annotations

from typing import Any

import pytest

from aspect.cards import nsfw_entries as ne

# "Pet Play (context)" from the Intimacy book, as on Abigail_623775de.png: an
# innocent primary key, gated on explicit secondary keys (cut to a few of 90).
PET_PLAY = {
    "keys": ["collar", "leash"],
    "secondary_keys": ["sex", "fuck me", "fuck her", "cock", "moan", "inside me", "breed me"],
}


def _entry(keys: list[str], secondary: list[str] | None = None, **extra: Any) -> dict[str, Any]:
    return {"keys": keys, "secondary_keys": secondary or [], "content": "…", **extra}


@pytest.mark.parametrize(
    ("card", "keys"),
    [
        # Lucia_5772793.png, "Oral Sex - Giving": mixed into a character book.
        (
            "Lucia",
            ["blowjob", "blow", "suck", "sucking", "mouth", "oral", "cock", "dick", "penis", "knees", "throat"],
        ),
        # Linn_5238441.png: one explicit key among plenty of innocent ones.
        ("Linn", ["slit", "between legs", "thighs", "wet", "fingers", "rub", "clit", "lips", "labia"]),
        # Iro_6054631.png, "Shower Sex".
        ("Iro", ["shower", "sex", "warm", "water", "wet", "skin", "slippery", "soap", "hands", "slide"]),
    ],
)
def test_an_explicit_primary_key_flags_the_entry(card: str, keys: list[str]):
    assert ne.is_nsfw(_entry(keys)), card


def test_an_explicit_secondary_key_flags_the_entry():
    assert ne.is_nsfw(PET_PLAY)


def test_a_not_logic_secondary_key_does_not():
    """Under NOT ANY / NOT ALL a secondary key means "don't fire when this
    appears" -- it says nothing about the entry itself."""
    for logic in (1, 2):
        assert not ne.is_nsfw({**PET_PLAY, "extensions": {"selectiveLogic": logic}})
    for logic in (0, 3):
        assert ne.is_nsfw({**PET_PLAY, "extensions": {"selectiveLogic": logic}})


@pytest.mark.parametrize(
    ("card", "keys"),
    [
        # Brookside Academy's "Mei", on ~40 cards: a character keyed on insults.
        ("Aika", ["Mei", "Nakahara", "Mei Nakahara", "Easy", "slut", "whore", "easy chick"]),
        # Catnip_Dealer_3613990.png: a faction, not a position.
        ("Catnip_Dealer", ["Isabella", "Ramirez", "Cowgirls", "Mexican", "Madre", "Mexico", "Cartel", "Cowgirl"]),
        # The word boundary has to hold against names and places.
        ("Adiosa", ["arms dealer", "Cockburn", "Falka", "secret lab", "Merlin", "Scholarium", "lab"]),
        ("Addie", ["about hawthorne, virginia"]),
        ("Crypto", ["Half-breed", "Pell", "Pells", "Half breed"]),
        ("Aveline", ["languages", "common tongue", "travel", "roads", "journey", "old tongue"]),
        # The Intimacy book's "Kissing": too ambiguous a word to blast on.
        ("Abigail", ["kiss", "kisses", "kissed", "kissing", "make out", "french kiss"]),
    ],
)
def test_lore_that_only_looks_explicit_is_kept(card: str, keys: list[str]):
    assert not ne.is_nsfw(_entry(keys)), card


def test_matching_ignores_case_and_odd_shapes():
    assert ne.is_nsfw(_entry(["BDSM"]))
    assert ne.is_nsfw(_entry(["Doggy Style"]))
    assert not ne.is_nsfw(_entry(["analysis", "sextant", "Essex"]))
    assert not ne.is_nsfw("not an entry")
    assert not ne.is_nsfw({"keys": "sex", "content": "a string, not a list"})
    assert not ne.is_nsfw({"content": "constant entry, no keys -- not judged on prose"})


def test_nsfw_indices_are_book_positions():
    data = {"character_book": {"entries": [_entry(["Mei"]), PET_PLAY, _entry(["roads"]), _entry(["orgasm"])]}}
    assert ne.nsfw_indices(data) == (1, 3)
    assert ne.nsfw_indices({"name": "no book"}) == ()
