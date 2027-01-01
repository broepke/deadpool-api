"""Tests for the automatic season rollover."""
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from ..services import rollover
from ..services.picks import PicksService
from ..services.reporting import ReportingService
from ..services.rollover import SeasonRollover, ensure_current_season
from ..utils import season
from ..utils.dynamodb import DynamoDBClient
from .fake_dynamo import FakeResource, FakeTable


def person(pid, death_date=None, age=80):
    item = {"PK": f"PERSON#{pid}", "SK": "DETAILS", "Name": pid, "Age": age}
    return {**item, "DeathDate": death_date} if death_date else item


def pick(player, pid, year=2026, timestamp="2026-03-04T05:06:07"):
    return {"PK": f"PLAYER#{player}", "SK": f"PICK#{year}#{pid}", "PersonID": pid,
            "Year": year, "Timestamp": timestamp, "Type": "Pick"}


@pytest.fixture
def table():
    return FakeTable([
        {"PK": "PLAYER#p1", "SK": "DETAILS", "FirstName": "Ann", "LastName": "A"},
        {"PK": "PLAYER#p2", "SK": "DETAILS", "FirstName": "Bob", "LastName": "B"},
        {"PK": "YEAR#2026", "SK": "ORDER#1#PLAYER#p1", "Type": "DraftOrder"},
        {"PK": "YEAR#2026", "SK": "ORDER#2#PLAYER#p2", "Type": "DraftOrder"},
        person("alive"), person("odd#id"),
        person("dead2026", "2026-12-31"), person("dead2027", "2027-01-01"),
        pick("p1", "alive"), pick("p1", "dead2026"),
        pick("p2", "odd#id"), pick("p2", "dead2027"),
        pick("p1", "old", year=2025),
    ])


@pytest.fixture
def db(table):
    with patch("src.utils.dynamodb.boto3.resource", return_value=FakeResource(table)):
        yield DynamoDBClient()


@pytest.fixture(autouse=True)
def reset_ready_years():
    rollover._ready_years.clear()
    yield
    rollover._ready_years.clear()


def keys(table, year):
    return {k for k in table.items if k[1].startswith(f"PICK#{year}#")}


def test_carries_living_picks_and_draft_order(db, table):
    before = {k: dict(v) for k, v in table.items.items()}

    assert SeasonRollover(db).run(2027) is True

    assert keys(table, 2027) == {
        ("PLAYER#p1", "PICK#2027#alive"),
        ("PLAYER#p2", "PICK#2027#odd#id"),
        ("PLAYER#p2", "PICK#2027#dead2027"),  # died in the new season: counts
    }
    # Same data apart from the year
    assert table.items[("PLAYER#p1", "PICK#2027#alive")] == pick("p1", "alive", year=2027)
    assert ("YEAR#2027", "ORDER#1#PLAYER#p1") in table.items
    assert ("YEAR#2027", "ORDER#2#PLAYER#p2") in table.items
    # The finished season is untouched
    assert all(table.items[k] == v for k, v in before.items())


def test_runs_only_once(db, table):
    SeasonRollover(db).run(2027)
    del table.items[("PLAYER#p1", "PICK#2027#alive")]

    assert SeasonRollover(db).run(2027) is True
    assert ("PLAYER#p1", "PICK#2027#alive") not in table.items


def test_interrupted_run_is_completed_without_overwriting(db, table):
    table.fail_on_put = lambda item: item["SK"] == "PICK#2027#odd#id"
    with pytest.raises(RuntimeError):
        SeasonRollover(db).run(2027)
    assert ("ROLLOVER#2027", "METADATA") not in table.items

    table.fail_on_put = None
    table.items[("PLAYER#p1", "PICK#2027#alive")]["Timestamp"] = "kept"
    table.items[("YEAR#2027", "ORDER#9#PLAYER#p1")] = {
        "PK": "YEAR#2027", "SK": "ORDER#9#PLAYER#p1"}
    assert SeasonRollover(db).run(2027) is True

    assert len(keys(table, 2027)) == 3
    assert table.items[("PLAYER#p1", "PICK#2027#alive")]["Timestamp"] == "kept"
    assert ("YEAR#2027", "ORDER#1#PLAYER#p1") not in table.items


def test_nothing_to_roll_forward(db, table):
    assert SeasonRollover(db).run(2031) is False
    assert ("ROLLOVER#2031", "METADATA") not in table.items


async def test_dependency_retries_after_failure(db, table):
    with patch("src.services.rollover.current_year", return_value=2027):
        table.fail_on_put = lambda item: True
        await ensure_current_season()  # must not raise
        assert keys(table, 2027) == set()

        table.fail_on_put = None
        await ensure_current_season()
        assert len(keys(table, 2027)) == 3


async def test_leaderboard_only_scores_deaths_in_its_own_year(db):
    SeasonRollover(db).run(2027)
    service = PicksService(db)

    scores = {}
    for year in (2026, 2027):
        board = (await service.get_leaderboard(year))["data"]
        scores[year] = {entry.player_id: entry.score for entry in board}

    assert scores[2026] == {"p1": 70, "p2": 0}
    assert scores[2027] == {"p1": 0, "p2": 70}


async def test_time_analytics_counts_carried_picks_in_january(db, table):
    del table.items[("PLAYER#p2", "PICK#2026#odd#id")]
    SeasonRollover(db).run(2027)
    result = await ReportingService(db).get_time_analytics(2027)
    assert [(d["period"], d["pick_count"]) for d in result["data"]] == [("2027-01", 2)]


@pytest.mark.parametrize("utc, expected", [
    (datetime(2027, 1, 1, 4, 59, tzinfo=timezone.utc), 2026),
    (datetime(2027, 1, 1, 5, 0, tzinfo=timezone.utc), 2027),
])
def test_season_flips_at_midnight_eastern(utc, expected):
    with patch.object(season, "datetime") as mock_datetime:
        mock_datetime.now.side_effect = lambda tz: utc.astimezone(tz)
        assert season.current_year() == expected
