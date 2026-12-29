"""`aspect.state.lorebook_toggles` -- the switched-off set on disk."""

from __future__ import annotations

from pathlib import Path

import pytest

from aspect.state.lorebook_toggles import LorebookToggles
from aspect.state.lorebook_toggles import Switches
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


def test_nsfw_filter_is_off_until_set_and_keeps_the_disabled_list(tmp_path: Path):
    store = LorebookToggles(tmp_path / "disabled_lorebooks.json")
    assert store.switches().nsfw_filter is False
    store.set_enabled("jai:a", False)
    store.set_nsfw_filter(True)
    assert LorebookToggles(store.path).switches() == Switches(frozenset({"jai:a"}), True)
    store.set_enabled("jai:b", False)
    assert LorebookToggles(store.path).switches() == Switches(frozenset({"jai:a", "jai:b"}), True)
    store.set_nsfw_filter(False)
    assert LorebookToggles(store.path).switches() == Switches(frozenset({"jai:a", "jai:b"}), False)


def test_a_file_from_before_the_filter_reads_as_filter_off(tmp_path: Path):
    path = tmp_path / "disabled_lorebooks.json"
    path.write_text('{"disabled": ["jai:a"]}')
    assert LorebookToggles(path).switches() == Switches(frozenset({"jai:a"}), False)


def test_a_damaged_filter_flag_raises(tmp_path: Path):
    path = tmp_path / "disabled_lorebooks.json"
    path.write_text('{"disabled": [], "nsfw_filter": "yes"}')
    with pytest.raises(TogglesError):
        LorebookToggles(path).switches()


def test_update_switches_several_keys_in_one_write(tmp_path: Path):
    store = LorebookToggles(tmp_path / "disabled_lorebooks.json")
    store.set_enabled("jai:a", False)
    store.set_enabled("jai:b", False)
    assert store.update(enable={"jai:a", "jai:b"}, disable={"lineage:lb-1"}) == {"lineage:lb-1"}
    assert LorebookToggles(store.path).disabled() == {"lineage:lb-1"}


def test_update_refuses_a_blank_key(tmp_path: Path):
    with pytest.raises(TogglesError):
        LorebookToggles(tmp_path / "disabled_lorebooks.json").update(disable={" "})
