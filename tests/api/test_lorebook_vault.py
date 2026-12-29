"""`/api/v1/lorebook-vault` -- uploading SillyTavern worlds and grouping them into
lineages beside the lorebooks the cards carry.

Runs the real fixture worlds (tests/fixtures/st_worlds) against an archive
holding the cards they came from: Thea's card carries the five-book composite
her world was imported from, and Feu's carries Creaforial World as it was edited
in SillyTavern.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from aspect.cards import st_world
from aspect.config import settings
from tests.conftest import card_png
from tests.conftest import jai_extensions

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "st_worlds"
VAULT = "/api/v1/lorebook-vault"


def _raw(name: str) -> bytes:
    return (FIXTURES / f"{name}.json").read_bytes()


@pytest.fixture
def client(archive_dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch):
    from fastapi.testclient import TestClient

    from aspect.server import app

    monkeypatch.setattr(settings, "trash_dir", archive_dirs["characters"].parent / "trash")
    characters = archive_dirs["characters"]
    thea_book = json.loads(_raw("thea_composite"))["originalData"]
    (characters / "Thea_04327bca.png").write_bytes(
        card_png(
            "Thea",
            character_book=thea_book,
            extensions=jai_extensions("04327bca-0000-0000-0000-000000000000"),
        )
    )
    feu = st_world.parse(_raw("creaforial_edited"), "Creaforial World.json")
    (characters / "Feu_142c70ef.png").write_bytes(
        card_png(
            "Feu",
            character_book={"name": "Creaforial World [Feu]", "entries": list(feu.entries)},
            extensions=jai_extensions("142c70ef-0000-0000-0000-000000000000", source_kind="chub"),
        )
    )
    with TestClient(app) as test_client:
        yield test_client


def _preview(client: Any, name: str, filename: str | None = None) -> dict[str, Any]:
    response = client.post(f"{VAULT}/preview", files={"file": (filename or f"{name}.json", _raw(name))})
    assert response.status_code == 200, response.text
    return response.json()


def _import(client: Any, name: str, plan: list[dict[str, Any]], filename: str | None = None) -> dict[str, Any]:
    response = client.post(
        f"{VAULT}/import",
        files={"file": (filename or f"{name}.json", _raw(name))},
        data={"plan": json.dumps(plan), "file_modified": "1767000000000"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _suggested(preview: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"target": s["suggestion"]["target"], "name": s["suggestion"]["name"]} for s in preview["slots"]]


def _vault(client: Any) -> dict[str, Any]:
    response = client.get(VAULT)
    assert response.status_code == 200, response.text
    return response.json()


def test_an_empty_vault(client):
    assert _vault(client) == {"lineages": []}


def test_preview_writes_nothing(client):
    _preview(client, "icarus_bare")
    assert _vault(client) == {"lineages": []}
    assert not settings.lorebook_vault_dir.exists()


def test_a_composite_already_on_a_card_is_recognised_and_nothing_is_stored_twice(client):
    preview = _preview(client, "thea_composite")
    assert len(preview["slots"]) == 5
    assert not preview["edited"]
    first = preview["slots"][0]
    assert first["source_title"] == "Naidelyn - The World"
    assert first["source_ref"].startswith("jai:")
    assert first["parts"][0]["same_as"][0]["key"] == first["source_ref"]
    assert first["parts"][0]["same_as"][0]["example"] == "Thea_04327bca.png"

    result = _import(client, "thea_composite", _suggested(preview))
    assert (result["created"], result["unchanged"], len(result["lineages"])) == (0, 5, 5)

    lineages = _vault(client)["lineages"]
    assert sorted(lin["name"] for lin in lineages) == sorted(s["source_title"] for s in preview["slots"])
    # Each lineage holds the card lorebook it is, and nothing else.
    for lineage in lineages:
        (member,) = lineage["members"]
        assert member["kind"] == "card"
        assert member["cards"] == 1
    # Nothing was stored, so the file was not kept either.
    assert not any((settings.lorebook_vault_dir / "files").glob("*.json"))


def test_an_edited_world_lands_as_its_original_then_the_edit(client):
    preview = _preview(client, "creaforial_edited", "Creaforial World.json")
    assert preview["edited"]
    assert preview["name"] == "Creaforial World"
    (slot,) = preview["slots"]
    assert [p["origin"] for p in slot["parts"]] == ["original", "current"]
    # The edit is what Feu's card carries now; nothing carries the original.
    assert slot["parts"][0]["same_as"] == []
    assert slot["parts"][1]["same_as"][0]["example"] == "Feu_142c70ef.png"

    result = _import(client, "creaforial_edited", _suggested(preview), "Creaforial World.json")
    assert (result["created"], result["unchanged"]) == (2, 0)
    (lineage,) = _vault(client)["lineages"]
    assert lineage["name"] == "Creaforial World"
    assert [(m["origin"], m["entry_count"]) for m in lineage["members"]] == [("original", 11), ("current", 10)]
    assert lineage["members"][1]["filename"] == "Creaforial World.json"


def test_the_same_file_twice_is_a_duplicate(client):
    plan = _suggested(_preview(client, "icarus_bare"))
    first = _import(client, "icarus_bare", plan)
    assert first["created"] == 1
    assert _preview(client, "icarus_bare")["duplicate"]
    again = _import(client, "icarus_bare", plan)
    assert again["duplicate"]
    assert len(_vault(client)["lineages"]) == 1


def test_a_revision_is_suggested_into_the_lineage_of_the_book_it_is_stamped_with(client):
    _import(client, "thea_composite", _suggested(_preview(client, "thea_composite")))
    # A one-book world grown from "Naidelyn - The World", keeping its stale stamp.
    blob = json.loads(_raw("thea_composite"))
    first = blob["originalData"]["extensions"]["jai_sources"][0]
    blob["originalData"]["extensions"]["jai_sources"] = [first]
    response = client.post(f"{VAULT}/preview", files={"file": ("Naidelyn grown.json", json.dumps(blob).encode())})
    (slot,) = response.json()["slots"]
    target = next(lin for lin in _vault(client)["lineages"] if lin["name"] == "Naidelyn - The World")
    assert slot["suggestion"]["target"] == target["id"]
    assert "stamped" in slot["suggestion"]["reason"]


def test_a_later_upload_is_suggested_into_the_lineage_that_holds_its_text(client):
    _import(client, "icarus_bare", _suggested(_preview(client, "icarus_bare")))
    (lineage,) = _vault(client)["lineages"]
    blob = json.loads(_raw("icarus_bare"))
    blob["name"] = "Icarus, renamed"
    response = client.post(f"{VAULT}/preview", files={"file": ("other.json", json.dumps(blob).encode())})
    (slot,) = response.json()["slots"]
    assert slot["suggestion"]["target"] == lineage["id"]
    assert slot["parts"][0]["in_vault"] == lineage["id"]


def test_the_plan_has_to_cover_every_slot(client):
    response = client.post(
        f"{VAULT}/import",
        files={"file": ("thea.json", _raw("thea_composite"))},
        data={"plan": json.dumps([{"target": "new"}])},
    )
    assert response.status_code == 422
    assert "5 lorebooks" in response.json()["detail"]


def test_an_unknown_target_lineage_is_a_404(client):
    response = client.post(
        f"{VAULT}/import",
        files={"file": ("icarus.json", _raw("icarus_bare"))},
        data={"plan": json.dumps([{"target": "lb-nope"}])},
    )
    assert response.status_code == 404


def test_a_file_that_is_not_a_lorebook_is_refused(client):
    response = client.post(f"{VAULT}/preview", files={"file": ("x.json", b'{"name": "x"}')})
    assert response.status_code == 422


def test_an_uploaded_file_downloads_byte_for_byte(client):
    _import(client, "creaforial_edited", [{"target": "new"}], "Creaforial World.json")
    member = _vault(client)["lineages"][0]["members"][0]
    response = client.get(f"{VAULT}/files/{member['file']}")
    assert response.status_code == 200
    assert response.content == _raw("creaforial_edited")
    assert "Creaforial%20World.json" in response.headers["content-disposition"]


def test_rename_reorder_and_fork(client):
    _import(client, "creaforial_edited", [{"target": "new"}])
    _import(client, "icarus_bare", [{"target": "new", "name": "Icarus"}])
    lineages = {lin["name"]: lin for lin in _vault(client)["lineages"]}
    creaforial, icarus = lineages["creaforial_edited"], lineages["Icarus"]

    members = [m["member"] for m in creaforial["members"]]
    response = client.patch(
        f"{VAULT}/lineages/{creaforial['id']}", json={"name": "Creaforial", "members": members[::-1]}
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Creaforial"
    assert [m["member"] for m in response.json()["members"]] == members[::-1]

    forked = client.patch(f"{VAULT}/lineages/{icarus['id']}", json={"fork_of": creaforial["id"]})
    assert forked.json()["fork_of"] == creaforial["id"]
    # Leaving fork_of out leaves it alone; null clears it.
    assert client.patch(f"{VAULT}/lineages/{icarus['id']}", json={"name": "Icarus"}).json()["fork_of"]
    assert client.patch(f"{VAULT}/lineages/{icarus['id']}", json={"fork_of": None}).json()["fork_of"] is None

    bad = client.patch(f"{VAULT}/lineages/{creaforial['id']}", json={"members": members[:1]})
    assert bad.status_code == 409


def test_moving_a_version_and_deleting_one(client):
    _import(client, "creaforial_edited", [{"target": "new"}])
    (lineage,) = _vault(client)["lineages"]
    original = lineage["members"][0]["member"]
    other = client.post(f"{VAULT}/lineages", json={"name": "Elsewhere"}).json()

    moved = client.put(f"{VAULT}/lineages/{other['id']}/members/{original}")
    assert [m["member"] for m in moved.json()["members"]] == [original]

    kept = client.delete(f"{VAULT}/lineages/{other['id']}/members/{original}")
    assert kept.json()["members"] == []
    # The other version still comes from the file, so the file stays.
    assert any((settings.lorebook_vault_dir / "files").glob("*.json"))

    assert client.delete(f"{VAULT}/lineages/{lineage['id']}").status_code == 204
    assert not any((settings.lorebook_vault_dir / "files").glob("*.json"))
    assert [lin["name"] for lin in _vault(client)["lineages"]] == ["Elsewhere"]


def test_a_card_lorebook_can_be_put_into_a_lineage(client):
    other = client.post(f"{VAULT}/lineages", json={"name": "Naidelyn"}).json()
    key = _preview(client, "thea_composite")["slots"][2]["source_ref"]
    response = client.put(f"{VAULT}/lineages/{other['id']}/members/{key}")
    (member,) = response.json()["members"]
    assert (member["kind"], member["title"], member["cards"]) == ("card", "Naidelyn - Religion", 1)
    assert client.put(f"{VAULT}/lineages/{other['id']}/members/not-a-key").status_code == 409
