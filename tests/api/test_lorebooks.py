"""`/api/v1/lorebooks` and the lorebook cut in `GET /characters/{id}/png`."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.cards.test_lorebook_filter import BELLWEATHER
from tests.cards.test_lorebook_filter import INTIMACY
from tests.cards.test_lorebook_filter import NORTHLAKE
from tests.cards.test_lorebook_filter import envelope
from tests.cards.test_lorebook_filter import viola_book
from tests.conftest import card_png
from tests.conftest import jai_extensions

PNG = "/api/v1/characters/{}/png"


@pytest.fixture
def client(archive_dirs: dict[str, Path]):
    from fastapi.testclient import TestClient

    from aspect.server import app

    characters = archive_dirs["characters"]
    viola_ext = jai_extensions("04c80d79-0000-0000-0000-000000000000")
    viola_ext["jai"]["linkedAt"] = "2026-12-10T00:00:00Z"
    viola_ext["jai"]["scripts"] = [
        {
            "id": INTIMACY,
            "type": "lorebook",
            "title": "Intimacy: Positions, Kinks & Demi-Humans by @l7a",
            "description": "95 compact entries for positions, kinks and demi-human bodies.",
            "creator_name": "Nyazen",
        }
    ]
    (characters / "Viola_04c80d79.png").write_bytes(
        card_png("Viola", character_book=viola_book(), extensions=viola_ext)
    )
    # A second card carrying one of the same lorebooks, older and with a
    # different entry count, and one with no lorebook record at all.
    older = viola_book()
    older["entries"] = older["entries"][:3]
    older["extensions"]["jai_sources"] = older["extensions"]["jai_sources"][:1]
    older["extensions"]["jai_sources"][0]["entry_count"] = 3
    (characters / "Retsu_11111111.png").write_bytes(
        card_png("Retsu", character_book=older, extensions=jai_extensions("11111111-0000-0000-0000-000000000000"))
    )
    (characters / "Plain_22222222.png").write_bytes(
        card_png(
            "Plain",
            character_book={"entries": [{"keys": ["a"], "content": "x"}]},
            extensions=jai_extensions("22222222-0000-0000-0000-000000000000"),
        )
    )
    with TestClient(app) as test_client:
        yield test_client


def test_list_groups_by_id_most_used_first(client):
    body = client.get("/api/v1/lorebooks").json()
    assert body["disabled"] == 0
    rows = body["lorebooks"]
    assert [r["id"] for r in rows] == [NORTHLAKE, BELLWEATHER, INTIMACY]
    northlake, _, intimacy = rows
    assert (northlake["cards"], northlake["entries_min"], northlake["entries_max"]) == (2, 3, 3)
    assert intimacy["key"] == f"jai:{INTIMACY}"
    assert intimacy["author"] == "Nyazen"
    assert intimacy["description"].startswith("95 compact entries")
    assert intimacy["preview"][:2] == ["Scene Flow", "Kissing"]
    assert all(r["enabled"] for r in rows)


def test_toggle_round_trip(client, archive_dirs):
    url = f"/api/v1/lorebooks/jai/{INTIMACY}"
    assert client.put(url, json={"enabled": False}).json() == {"key": f"jai:{INTIMACY}", "enabled": False}
    body = client.get("/api/v1/lorebooks").json()
    assert body["disabled"] == 1
    assert [r["enabled"] for r in body["lorebooks"]] == [True, True, False]
    assert archive_dirs["disabled_lorebooks"].is_file()

    client.put(url, json={"enabled": True})
    assert client.get("/api/v1/lorebooks").json()["disabled"] == 0


def test_unknown_source_is_refused(client):
    assert client.put(f"/api/v1/lorebooks/chub/{INTIMACY}", json={"enabled": False}).status_code == 422


def test_download_is_the_file_until_something_on_it_is_off(client, archive_dirs):
    path = archive_dirs["characters"] / "Viola_04c80d79.png"
    response = client.get(PNG.format("Viola_04c80d79.png"))
    assert response.content == path.read_bytes()
    assert response.headers["cache-control"] == "no-cache"

    # Switching off a lorebook this card does not carry changes nothing.
    client.put("/api/v1/lorebooks/jai/not-on-viola", json={"enabled": False})
    assert client.get(PNG.format("Viola_04c80d79.png")).content == path.read_bytes()


def test_download_cuts_a_switched_off_lorebook_and_leaves_the_card_alone(client, archive_dirs):
    path = archive_dirs["characters"] / "Viola_04c80d79.png"
    stored = path.read_bytes()
    client.put(f"/api/v1/lorebooks/jai/{INTIMACY}", json={"enabled": False})

    response = client.get(PNG.format("Viola_04c80d79.png"))
    assert response.status_code == 200
    assert response.headers["x-lorebook-entries-removed"] == "5"
    assert 'filename="Viola_04c80d79.png"' in response.headers["content-disposition"]
    _, data = envelope(response.content)
    assert len(data["character_book"]["entries"]) == 5
    assert path.read_bytes() == stored

    # The same cut revalidates; a different cut does not.
    etag = response.headers["etag"]
    assert client.get(PNG.format("Viola_04c80d79.png"), headers={"If-None-Match": etag}).status_code == 304
    client.put(f"/api/v1/lorebooks/jai/{NORTHLAKE}", json={"enabled": False})
    again = client.get(PNG.format("Viola_04c80d79.png"), headers={"If-None-Match": etag})
    assert again.status_code == 200
    assert again.headers["x-lorebook-entries-removed"] == "8"

    # Switched back on, the download is the file again -- even to a browser
    # still holding the filtered copy's validator.
    client.put(f"/api/v1/lorebooks/jai/{INTIMACY}", json={"enabled": True})
    client.put(f"/api/v1/lorebooks/jai/{NORTHLAKE}", json={"enabled": True})
    back = client.get(PNG.format("Viola_04c80d79.png"), headers={"If-None-Match": etag})
    assert back.status_code == 200
    assert back.content == stored


def test_a_damaged_switch_file_refuses_the_download(client, archive_dirs):
    archive_dirs["disabled_lorebooks"].write_text("{nope")
    assert client.get(PNG.format("Viola_04c80d79.png")).status_code == 500


# --- the NSFW filter ------------------------------------------------------

NSFW = "/api/v1/lorebooks/nsfw-filter"


@pytest.fixture
def explicit_client(client, archive_dirs):
    """Adds a card with no lorebook record (a Chub import, say) carrying one
    explicit entry among lore, and rescans so the index sees it."""
    (archive_dirs["characters"] / "Hayley_33333333.png").write_bytes(
        card_png(
            "Hayley",
            character_book={
                "entries": [
                    {"keys": ["Hayley"], "content": "lore"},
                    {"keys": ["orgasm", "climax"], "content": "not lore"},
                ]
            },
            extensions=jai_extensions("33333333-0000-0000-0000-000000000000"),
        )
    )
    from aspect.api.v1 import _shared

    _shared.index().refresh()
    return client


def test_filter_is_off_by_default_and_reports_its_reach(explicit_client):
    body = explicit_client.get("/api/v1/lorebooks").json()
    assert body["nsfw_filter"] is False
    assert (body["nsfw_entries"], body["nsfw_cards"]) == (1, 1)


def test_filter_round_trip(explicit_client, archive_dirs):
    assert explicit_client.put(NSFW, json={"enabled": True}).json() == {"enabled": True}
    assert explicit_client.get("/api/v1/lorebooks").json()["nsfw_filter"] is True
    explicit_client.put(f"/api/v1/lorebooks/jai/{INTIMACY}", json={"enabled": False})
    explicit_client.put(NSFW, json={"enabled": False})
    body = explicit_client.get("/api/v1/lorebooks").json()
    assert (body["nsfw_filter"], body["disabled"]) == (False, 1)


def test_download_drops_flagged_entries_only_with_the_filter_on(explicit_client, archive_dirs):
    path = archive_dirs["characters"] / "Hayley_33333333.png"
    stored = path.read_bytes()
    url = PNG.format("Hayley_33333333.png")
    assert explicit_client.get(url).content == stored

    explicit_client.put(NSFW, json={"enabled": True})
    response = explicit_client.get(url)
    assert response.headers["x-lorebook-entries-removed"] == "1"
    _, data = envelope(response.content)
    assert [e["content"] for e in data["character_book"]["entries"]] == ["lore"]
    assert path.read_bytes() == stored
    etag = response.headers["etag"]
    assert explicit_client.get(url, headers={"If-None-Match": etag}).status_code == 304

    # A card with nothing flagged is still the file itself.
    plain = archive_dirs["characters"] / "Plain_22222222.png"
    assert explicit_client.get(PNG.format("Plain_22222222.png")).content == plain.read_bytes()

    explicit_client.put(NSFW, json={"enabled": False})
    back = explicit_client.get(url, headers={"If-None-Match": etag})
    assert (back.status_code, back.content) == (200, stored)


# --- the detail page's view of the same cut --------------------------------

DETAIL = "/api/v1/characters/{}"


def test_detail_lists_the_cards_lorebooks_with_nothing_cut(client):
    export = client.get(DETAIL.format("Viola_04c80d79.png")).json()["lore_export"]
    assert [(b["key"], b["start"], b["entry_count"], b["enabled"]) for b in export["lorebooks"]] == [
        (f"jai:{NORTHLAKE}", 0, 3, True),
        (f"jai:{BELLWEATHER}", 3, 2, True),
        (f"jai:{INTIMACY}", 5, 5, True),
    ]
    assert export["lorebooks"][2]["title"].startswith("Intimacy")
    assert export["cut"] == []


def test_detail_cut_matches_what_the_download_leaves_out(client):
    client.put(f"/api/v1/lorebooks/jai/{INTIMACY}", json={"enabled": False})
    detail = client.get(DETAIL.format("Viola_04c80d79.png"))
    export = detail.json()["lore_export"]
    assert [b["enabled"] for b in export["lorebooks"]] == [True, True, False]
    assert export["cut"] == [{"index": i, "reason": "off", "lorebook": f"jai:{INTIMACY}"} for i in range(5, 10)]
    removed = client.get(PNG.format("Viola_04c80d79.png")).headers["x-lorebook-entries-removed"]
    assert len(export["cut"]) == int(removed)


def test_detail_etag_ignores_the_switches(client):
    """The detail ETag is the write precondition: a switch must not move it, or
    every open editor's next save would answer 412."""
    before = client.get(DETAIL.format("Viola_04c80d79.png")).headers["etag"]
    client.put(f"/api/v1/lorebooks/jai/{INTIMACY}", json={"enabled": False})
    assert client.get(DETAIL.format("Viola_04c80d79.png")).headers["etag"] == before


def test_detail_without_a_lorebook_record_or_readable_switches(client, archive_dirs):
    assert client.get(DETAIL.format("Plain_22222222.png")).json()["lore_export"] == {"lorebooks": [], "cut": []}
    archive_dirs["disabled_lorebooks"].write_text("{nope")
    detail = client.get(DETAIL.format("Viola_04c80d79.png"))
    assert detail.status_code == 200
    assert detail.json()["lore_export"] is None


def test_detail_marks_nsfw_cuts_and_counts_each_entry_once(explicit_client):
    explicit_client.put(NSFW, json={"enabled": True})
    export = explicit_client.get(DETAIL.format("Hayley_33333333.png")).json()["lore_export"]
    assert export == {"lorebooks": [], "cut": [{"index": 1, "reason": "nsfw", "lorebook": None}]}


# --- lineage switches (the lorebook vault) ----------------------------------

VAULT = "/api/v1/lorebook-vault"


def _lineage(client, name: str, *members: str) -> str:
    response = client.post(f"{VAULT}/lineages", json={"name": name, "members": list(members)})
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _row(client, lorebook_id: str) -> dict:
    return next(r for r in client.get("/api/v1/lorebooks").json()["lorebooks"] if r["id"] == lorebook_id)


def test_a_switched_off_lineage_cuts_every_card_lorebook_it_holds(client, archive_dirs):
    path = archive_dirs["characters"] / "Viola_04c80d79.png"
    stored = path.read_bytes()
    lineage = _lineage(client, "Intimacy", f"jai:{INTIMACY}", f"jai:{NORTHLAKE}")
    assert _row(client, INTIMACY)["lineage_name"] == "Intimacy"

    off = client.put(f"{VAULT}/lineages/{lineage}/enabled", json={"enabled": False})
    assert off.json()["enabled"] is False
    # Each card lorebook in it reads as off, though its own switch was never touched.
    assert not _row(client, INTIMACY)["enabled"]
    assert not _row(client, NORTHLAKE)["enabled"]
    assert _row(client, BELLWEATHER)["enabled"]

    response = client.get(PNG.format("Viola_04c80d79.png"))
    assert response.headers["x-lorebook-entries-removed"] == "8"
    assert path.read_bytes() == stored
    # The card detail says the same as the download.
    cut = client.get("/api/v1/characters/Viola_04c80d79.png").json()["lore_export"]["cut"]
    assert len(cut) == 8

    # A card lorebook moved into an off lineage is off with it.
    client.put(f"{VAULT}/lineages/{lineage}/members/jai:{BELLWEATHER}")
    assert not _row(client, BELLWEATHER)["enabled"]


def test_switching_a_lineage_on_brings_back_every_copy_even_ones_switched_off_alone(client):
    client.put(f"/api/v1/lorebooks/jai/{INTIMACY}", json={"enabled": False})
    lineage = _lineage(client, "Intimacy", f"jai:{INTIMACY}")
    client.put(f"{VAULT}/lineages/{lineage}/enabled", json={"enabled": False})

    on = client.put(f"{VAULT}/lineages/{lineage}/enabled", json={"enabled": True})
    assert on.json()["enabled"] is True
    assert _row(client, INTIMACY)["enabled"]
    assert client.get("/api/v1/lorebooks").json()["disabled"] == 0


def test_a_fork_keeps_its_own_switch(client):
    root = _lineage(client, "Northlake", f"jai:{NORTHLAKE}")
    fork = _lineage(client, "Northlake (Post Hana)", f"jai:{BELLWEATHER}")
    client.patch(f"{VAULT}/lineages/{fork}", json={"fork_of": root})
    client.put(f"{VAULT}/lineages/{root}/enabled", json={"enabled": False})
    assert not _row(client, NORTHLAKE)["enabled"]
    assert _row(client, BELLWEATHER)["enabled"]


def test_deleting_a_lineage_clears_its_switch(client):
    lineage = _lineage(client, "Intimacy", f"jai:{INTIMACY}")
    client.put(f"{VAULT}/lineages/{lineage}/enabled", json={"enabled": False})
    assert client.delete(f"{VAULT}/lineages/{lineage}").status_code == 204
    assert _row(client, INTIMACY)["enabled"]
    assert _row(client, INTIMACY)["lineage_id"] is None
    assert client.get("/api/v1/lorebooks").json()["disabled"] == 0


def test_a_damaged_vault_refuses_the_download_once_a_lineage_is_off(client, archive_dirs):
    lineage = _lineage(client, "Intimacy", f"jai:{INTIMACY}")
    client.put(f"{VAULT}/lineages/{lineage}/enabled", json={"enabled": False})
    (archive_dirs["lorebook_vault"] / "library.json").write_text("{nope")
    assert client.get(PNG.format("Viola_04c80d79.png")).status_code == 500


def test_a_damaged_vault_costs_nothing_while_no_lineage_is_off(client, archive_dirs):
    _lineage(client, "Intimacy", f"jai:{INTIMACY}")
    (archive_dirs["lorebook_vault"] / "library.json").write_text("{nope")
    path = archive_dirs["characters"] / "Viola_04c80d79.png"
    assert client.get(PNG.format("Viola_04c80d79.png")).content == path.read_bytes()


def test_a_lineage_counts_each_card_once(client):
    # Viola carries both books; Retsu carries Northlake only.
    lineage = client.post(
        f"{VAULT}/lineages", json={"name": "Two", "members": [f"jai:{INTIMACY}", f"jai:{NORTHLAKE}"]}
    ).json()
    assert lineage["cards"] == 2
