"""Tests for age-based odds, the scouting report, and the draft order list."""
from datetime import date
from unittest.mock import patch

import pytest

from ..services.scouting import ScoutingService
from ..utils.dynamodb import DynamoDBClient
from ..utils import scoring
from ..utils.mortality import annual_risk, outlook
from .test_deadpool_router import BASE, client


def test_full_year_matches_the_table():
    chance, points = outlook(date(1937, 1, 1), date(2027, 1, 1), date(2028, 1, 1))
    assert chance == pytest.approx(annual_risk(90), rel=0.01)
    assert points == pytest.approx(chance * 60)


def test_birthday_splits_the_period():
    chance, points = outlook(date(1937, 7, 1), date(2027, 1, 1), date(2028, 1, 1))
    assert annual_risk(89) < chance < annual_risk(90)
    assert 60 < points / chance < 61


@pytest.mark.parametrize("born", [date(1920, 2, 29), date(1905, 5, 5), date(2026, 12, 31)])
def test_unusual_birth_dates(born):
    chance, _ = outlook(born, date(2027, 2, 28), date(2028, 1, 1))
    assert 0 < chance < 0.5


def test_nothing_left_at_season_end():
    assert outlook(date(1937, 1, 1), date(2028, 1, 1), date(2028, 1, 1)) == (0, 0)


class DB:
    people = {
        "old": {"name": "Old", "metadata": {"BirthDate": "1930-01-01"}},
        "young": {"name": "Young", "metadata": {"BirthDate": "1990-01-01"}},
        "mystery": {"name": "Mystery", "metadata": {}},
        "dead": {"name": "Dead", "metadata": {
            "BirthDate": "1947-01-01", "DeathDate": "2027-02-01", "Age": 80}},
    }
    picks = {"a": ["young", "mystery"], "b": ["old", "dead"], "c": []}

    async def get_players(self, year):
        return [{"id": i, "name": i.upper()} for i in self.picks]

    async def batch_get_player_picks(self, ids, year=None):
        return {i: [{"person_id": p} for p in self.picks[i]] for i in ids}

    async def batch_get_people(self, ids):
        return {i: self.people[i] for i in ids}


async def test_scouting_report():
    with patch("src.services.scouting._today", return_value=date(2027, 6, 1)):
        report = await ScoutingService(DB()).get_scouting()
    b, a, c = report["players"]
    assert (b["player_name"], b["score"]) == ("B", 70)
    assert [p["name"] for p in b["picks"]] == ["Old"]  # the dead pick is in the score
    assert b["projected"] == pytest.approx(70 + b["picks"][0]["expected_points"])
    assert b["hit_chance"] == pytest.approx(b["picks"][0]["chance"])
    assert [(p["name"], p["age"]) for p in a["picks"]] == [("Young", 37), ("Mystery", None)]
    assert a["average_age"] == 37
    assert (c["projected"], c["hit_chance"], c["average_age"]) == (0, 0, None)


async def test_scouting_report_follows_the_seasons_rule():
    with patch("src.services.scouting._today", return_value=date(2027, 6, 1)), \
         patch.dict(scoring.RULES, {2027: scoring.ODDS_CAPPED}):
        report = await ScoutingService(DB()).get_scouting()
    players = {p["player_id"]: p for p in report["players"]}
    old, young = players["b"]["picks"][0], players["a"]["picks"][0]
    assert players["b"]["score"] == 50  # died at 80
    assert (old["age"], old["points"]) == (97, 21)
    assert (young["age"], young["points"]) == (37, 150)
    for pick in (old, young):
        assert pick["expected_points"] == pytest.approx(pick["chance"] * pick["points"])
    assert players["b"]["projected"] == pytest.approx(50 + old["expected_points"])


@pytest.mark.parametrize("query, expected", [("", ["p2", "p1"]), ("&player_id=p1", ["p1"])])
def test_draft_order_list(query, expected):
    with patch("src.utils.dynamodb.boto3"):
        db = DynamoDBClient()
    db.table.query.return_value = {"Items": [
        {"SK": "ORDER#2#PLAYER#p1"}, {"SK": "ORDER#1#PLAYER#p2"}]}
    db.table.get_item.return_value = {"Item": {"FirstName": "A", "LastName": "B"}}
    with patch("src.routers.deadpool.DynamoDBClient", return_value=db):
        resp = client.get(f"{BASE}/draft-order?year=2027{query}")
    assert resp.status_code == 200
    assert [o["player_id"] for o in resp.json()["data"]] == expected
