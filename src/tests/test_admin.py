"""Tests for admin access, recording deaths, and drafting for a player."""
from unittest.mock import patch

import pytest

from ..services import deaths
from ..utils import scoring
from ..utils.dynamodb import DynamoDBClient
from .test_deadpool_router import PLAYERS, FakeDB, caller

BASE = "/api/v1/deadpool/admin"


class AdminDB(FakeDB):
    async def is_admin(self, player_id):
        return player_id == "boss"

    async def record_death(self, person_id, death_date, birth_date, age):
        self._people[person_id]["metadata"].update(
            DeathDate=death_date, BirthDate=birth_date, Age=age, DeathSource="manual")

    async def clear_death(self, person_id, age):
        metadata = self._people[person_id]["metadata"]
        del metadata["DeathDate"], metadata["DeathSource"]
        metadata["Age"] = age


@pytest.fixture
def db():
    people = {
        "known": {"id": "known", "name": "Known", "metadata": {
            "BirthDate": "1950-06-15", "Age": 76, "WikiID": "Q1"}},
        "untracked": {"id": "untracked", "name": "Untracked", "metadata": {}},
        "auto": {"id": "auto", "name": "Auto", "metadata": {
            "BirthDate": "1930-01-01", "DeathDate": "2026-05-05", "Age": 96}},
    }
    picks = {"P1": [{"person_id": p, "year": 2027, "timestamp": "2027-01-01"} for p in people]}
    fake = AdminDB(players=PLAYERS, people=people, picks=picks)
    with patch("src.routers.admin.DynamoDBClient", return_value=fake), \
         patch("src.routers.deadpool.DynamoDBClient", return_value=fake), \
         patch("src.utils.admin.DynamoDBClient", return_value=fake), \
         patch.object(deaths, "_today", return_value=deaths.date(2027, 1, 10)):
        yield fake


@pytest.mark.parametrize("sub", [None, "P1"])
@pytest.mark.parametrize("method, path, body", [
    ("GET", "/deaths", None),
    ("POST", "/people/known/death", {"death_date": "2027-01-02"}),
    ("DELETE", "/people/known/death", None),
    ("POST", "/draft", {"name": "Someone", "player_id": "P1"}),
])
def test_only_admins_allowed(db, sub, method, path, body):
    resp = caller(sub).request(method, BASE + path, json=body)
    assert resp.status_code == 403
    assert "DeathDate" not in db._people["known"]["metadata"]
    assert db.created_picks == []


@pytest.mark.parametrize("sub, expected", [(None, False), ("P1", False), ("boss", True)])
def test_admin_status(db, sub, expected):
    assert caller(sub).get(f"{BASE}/me").json()["data"] == {"is_admin": expected}


def test_overview_lists_living_picks(db):
    data = caller("boss").get(f"{BASE}/deaths").json()["data"]
    assert [(p["name"], p["is_tracked"], p["player_name"]) for p in data["living"]] == [
        ("Known", True, "Player One"), ("Untracked", False, "Player One")]
    assert data["recorded"] == []


def test_record_and_undo(db):
    boss = caller("boss")
    resp = boss.post(f"{BASE}/people/known/death", json={"death_date": "2027-01-02"})
    assert resp.json()["data"] == {"name": "Known", "age": 76, "points": 74}
    assert [p["name"] for p in boss.get(f"{BASE}/deaths").json()["data"]["recorded"]] == ["Known"]

    assert boss.delete(f"{BASE}/people/known/death").status_code == 200
    assert "DeathDate" not in db._people["known"]["metadata"]


def test_points_follow_the_season_of_the_death(db):
    with patch.dict(scoring.RULES, {2027: scoring.ODDS_CAPPED}):
        boss = caller("boss")
        points = boss.get(f"{BASE}/deaths").json()["data"]["points"]
        assert (points["2026"][76], points["2027"][76]) == (74, 62)
        late = boss.post(f"{BASE}/people/known/death", json={"death_date": "2026-12-31"})
        assert late.json()["data"]["points"] == 74
        boss.delete(f"{BASE}/people/known/death")
        new = boss.post(f"{BASE}/people/known/death", json={"death_date": "2027-01-02"})
        assert new.json()["data"]["points"] == 62


@pytest.mark.parametrize("person, body, message", [
    ("untracked", {"death_date": "2027-01-02"}, "birth date is needed"),
    ("untracked", {"death_date": "2027-01-02", "birth_date": "2027-01-03"}, "before the birth"),
    ("known", {"death_date": "2027-01-11"}, "future"),
    ("auto", {"death_date": "2027-01-02"}, "already recorded"),
    ("nobody", {"death_date": "2027-01-02"}, "not found"),
])
def test_record_rejects_bad_input(db, person, body, message):
    resp = caller("boss").post(f"{BASE}/people/{person}/death", json=body)
    assert resp.status_code == 400
    assert message in resp.json()["detail"]


def test_birth_date_supplied_when_missing(db):
    resp = caller("boss").post(f"{BASE}/people/untracked/death",
                               json={"death_date": "2027-01-02", "birth_date": "1980-01-03"})
    assert resp.json()["data"]["age"] == 46


def test_cannot_undo_a_detected_death(db):
    resp = caller("boss").delete(f"{BASE}/people/auto/death")
    assert resp.status_code == 400
    assert db._people["auto"]["metadata"]["DeathDate"] == "2026-05-05"


def test_draft_for_player(db):
    resp = caller("boss").post(f"{BASE}/draft", json={"name": "Fresh Face", "player_id": "P2"})
    assert resp.status_code == 200
    assert db.created_picks[0][0] == "P2"


async def test_player_update_cannot_grant_admin():
    with patch("src.utils.dynamodb.boto3") as boto3:
        client = DynamoDBClient()
    client.table.get_item.return_value = {"Item": {"PK": "PLAYER#p1", "SK": "DETAILS"}}
    client.table.query.return_value = {"Items": []}
    await client.update_player("p1", {"metadata": {"IsAdmin": True, "Note": "ok"}})
    item = client.table.put_item.call_args.kwargs["Item"]
    assert "IsAdmin" not in item and item["Note"] == "ok"


OLD = "/api/v1/deadpool"


@pytest.mark.parametrize("sub", [None, "P1"])
@pytest.mark.parametrize("path, body", [
    ("/players/P1", {"name": "X"}),
    ("/people/known", {"name": "X", "metadata": {"DeathDate": "2027-01-01"}}),
    ("/draft-order/P1?year=2027&draft_order=1", None),
    ("/picks/P1", {"person_id": "known", "year": 2027}),
])
def test_edit_endpoints_are_admin_only(db, sub, path, body):
    assert caller(sub).put(OLD + path, json=body).status_code == 403
    assert db.created_people == [] and db.created_picks == []


def test_admin_passes_edit_checks(db):
    resp = caller("boss").put(f"{OLD}/people/known", json={"name": "Renamed"})
    assert resp.status_code == 200


@pytest.mark.parametrize("sub", [None, "P2"])
@pytest.mark.parametrize("method, path", [
    ("GET", "/players/P1"),
    ("PUT", "/players/P1/profile"),
    ("POST", "/players/P1/phone/request-verification"),
    ("POST", "/players/P1/phone/verify"),
])
def test_profiles_are_private(db, sub, method, path):
    assert caller(sub).request(method, OLD + path, json={}).status_code == 403


@pytest.mark.parametrize("sub", ["P1", "boss"])
def test_player_and_admin_can_read_profile(db, sub):
    assert caller(sub).get(f"{OLD}/players/P1").json()["data"]["name"] == "Player One"


@pytest.mark.parametrize("sub", [None, "P2", "boss"])
def test_plain_draft_is_only_for_yourself(db, sub):
    resp = caller(sub).post(f"{OLD}/draft", json={"name": "Fresh Face", "player_id": "P1"})
    assert resp.status_code == 403
    assert db.created_picks == []
