"""`aspect.cards.lore_print` -- a lorebook's identity by what its entries say."""

from __future__ import annotations

from aspect.cards.lore_print import fingerprint


def _entry(comment: str = "Setting", content: str = "The story is set here.", **extra: object) -> dict[str, object]:
    return {"comment": comment, "keys": ["a", "b"], "secondary_keys": [], "content": content, **extra}


def test_the_same_text_is_the_same_book_whatever_the_order():
    first, second = _entry("One", "x"), _entry("Two", "y")
    assert fingerprint([first, second]) == fingerprint([second, first])


def test_activation_settings_do_not_change_the_book():
    assert fingerprint([_entry(insertion_order=100, extensions={"depth": 4})]) == fingerprint(
        [_entry(insertion_order=5, extensions={"depth": 2}, enabled=False)]
    )


def test_the_multi_book_title_prefix_is_ignored():
    assert fingerprint([_entry("[Naidelyn - Religion] Setting")]) == fingerprint([_entry("Setting")])


def test_whitespace_and_key_order_are_folded():
    spaced = _entry(content="The  story\nis set   here.")
    spaced["keys"] = ["b", " a "]
    assert fingerprint([spaced]) == fingerprint([_entry()])


def test_a_change_of_words_is_a_different_book():
    assert fingerprint([_entry()]) != fingerprint([_entry(content="The story is set elsewhere.")])
    assert fingerprint([_entry()]) != fingerprint([_entry(comment="Renamed")])
