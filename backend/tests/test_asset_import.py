"""Adding a list of devices at once: all of it or none, logged one by one, in your own workspace."""

import pytest
from sqlalchemy import select

from app import models
from tests.test_isolation import world  # noqa: F401  (two workspaces)

LIST = [{"name": "Front counter iPad", "asset_type": "Tablet"}, {"name": "Office laptop", "asset_type": "Laptop", "owner": "Maya", "criticality": "high"}]


def names(client):
    """Every name, or the newest 100."""
    return [item["name"] for item in client.get("/assets?limit=100").json()["items"]]


def test_the_whole_list_is_added_and_logged(client):
    before = names(client)
    response = client.post("/assets/import", json={"assets": LIST})
    assert response.status_code == 201, response.text
    assert [item["name"] for item in response.json()] == ["Front counter iPad", "Office laptop"]
    assert response.json()[1]["owner"] == "Maya"
    assert sorted(names(client)) == sorted([*before, "Front counter iPad", "Office laptop"])
    logged = {event["entity_id"] for event in client.get("/audit").json()["items"] if event["action"] == "asset.create"}
    assert {str(item["id"]) for item in response.json()} <= logged


@pytest.mark.parametrize("bad", [{"name": ""}, {"criticality": "urgent"}, {"name": "x" * 161}, {"workspace_id": 1}, {"id": 1}])
def test_one_bad_row_and_none_is_added(client, bad):
    before = names(client)
    assert client.post("/assets/import", json={"assets": [*LIST, {**LIST[0], **bad}]}).status_code == 422
    assert names(client) == before


@pytest.mark.parametrize("count, status", [(0, 422), (200, 201), (201, 422)])
def test_how_many_at_once(client, count, status):
    response = client.post("/assets/import", json={"assets": [LIST[0]] * count})
    assert response.status_code == status
    # Other tests share this workspace, and look for their own devices on its first page.
    for item in response.json() if status == 201 else []:
        assert client.delete(f"/assets/{item['id']}").status_code == 204


def test_it_lands_in_your_own_workspace_only(world):  # noqa: F811
    before = names(world["b"])
    assert world["a"].post("/assets/import", json={"assets": LIST}).status_code == 201
    assert "Front counter iPad" in names(world["a"])
    assert names(world["b"]) == before
