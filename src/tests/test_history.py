"""Tests for the history report."""
from unittest.mock import patch

import pytest

from ..services.history import HistoryService, _age_band


def person(pid, birth, death=None, age=0):
    metadata = {"Age": age}
    if birth:
        metadata["BirthDate"] = birth
    if death:
        metadata["DeathDate"] = death
    return {"id": pid, "name": pid, "metadata": metadata}


class DB:
    players = {
        2023: {"a": "Ann", "b": "Bob"},
        2024: {"a": "Ann", "b": "Bob", "c": "Cat"},
        2025: {"a": "Ann", "c": "Cat"},
    }
    people = {
        "old": person("old", "1930-06-01", "2023-08-01", 93),
        "mid": person("mid", "1960-06-01", "2024-03-01", 63),
        "now": person("now", "1950-06-01", "2025-01-02", 74),
        "alive": person("alive", "1980-01-01"),
        "unknown": person("unknown", None, "2024-05-01", 50),
    }
    picks = {
        "a": [(2023, "old"), (2024, "alive"), (2025, "now")],
        "b": [(2023, "alive"), (2024, "mid"), (2025, "now")],  # not entered in 2025
        "c": [(2024, "unknown"), (2025, "alive")],
    }

    async def get_players(self, year):
        return [{"id": k, "name": v} for k, v in self.players[year].items()]

    async def batch_get_player_picks(self, ids, year=None):
        return {i: [{"year": y, "person_id": p} for y, p in self.picks[i]] for i in ids}

    async def batch_get_people(self, ids):
        return {i: self.people[i] for i in ids}


@pytest.fixture
async def history():
    with patch("src.services.history.current_year", return_value=2025):
        return await HistoryService(DB()).get_history()


async def test_all_time_standings(history):
    rows = [(p["player_name"], p["points"], p["hits"], p["wins"], p["average"])
            for p in history["players"]]
    # The current season adds points, but not a win or to the average
    assert rows == [("Ann", 133, 2, 1, 28), ("Cat", 100, 1, 1, 100), ("Bob", 87, 1, 0, 44)]
    assert history["players"][2]["seasons"] == [
        {"year": 2023, "score": 0, "rank": 2}, {"year": 2024, "score": 87, "rank": 2}]


async def test_ages_use_finished_seasons(history):
    ages = {a.pop("label"): a for a in history["ages"]}
    assert ages["90+"] == {"picks": 1, "deaths": 1, "points": 57, "current_picks": 0}
    assert ages["60s"] == {"picks": 1, "deaths": 1, "points": 87, "current_picks": 0}
    assert ages["Under 50"] == {"picks": 2, "deaths": 0, "points": 0, "current_picks": 1}
    assert ages["70s"] == {"picks": 0, "deaths": 0, "points": 0, "current_picks": 1}
    assert history["unknown_age_picks"] == 1


@pytest.mark.parametrize("birth, band", [
    ("1944-01-01", "80s"), ("1944-01-02", "70s"), ("2024-05-01", "Under 50"),
    (None, None), ("1944", None),
])
def test_age_band_at_start_of_season(birth, band):
    assert _age_band(birth, 2024) == band
