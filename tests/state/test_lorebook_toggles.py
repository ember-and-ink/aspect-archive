"""`aspect.state.lorebook_toggles` -- the switched-off set on disk."""

from __future__ import annotations

from pathlib import Path

import pytest

from aspect.state.lorebook_toggles import LorebookToggles
from aspect.state.lorebook_toggles import TogglesError


def test_missing_file_means_nothing_is_off(tmp_path: Path):
    assert LorebookToggles(tmp_path / "disabled_lorebooks.json").disabled() == frozenset()


def test_switch_off_and_back_on(tmp_path: Path):
    store = LorebookToggles(tmp_path / "disabled_lorebooks.json")
    assert store.set_enabled("jai:a", False) == {"jai:a"}
    assert store.set_enabled("saucepan:b", False) == {"jai:a", "saucepan:b"}
    assert store.set_enabled("jai:a", True) == {"saucepan:b"}
    assert LorebookToggles(store.path).disabled() == {"saucepan:b"}


def test_a_damaged_file_raises_rather_than_reading_as_all_on(tmp_path: Path):
    path = tmp_path / "disabled_lorebooks.json"
    path.write_text("{not json")
    with pytest.raises(TogglesError):
        LorebookToggles(path).disabled()
    path.write_text('{"something": []}')
    with pytest.raises(TogglesError):
        LorebookToggles(path).disabled()


def test_blank_key_is_refused(tmp_path: Path):
    with pytest.raises(TogglesError):
        LorebookToggles(tmp_path / "x.json").set_enabled("  ", False)
