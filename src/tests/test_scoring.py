"""Tests for the season scoring rules."""
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from ..main import app
from ..utils import scoring
from ..utils.scoring import ODDS_CAPPED, ORIGINAL, points_for, rule_for


@pytest.fixture(autouse=True)
def original_scoring():
    """Use the real rules here, not the ones conftest.py pins."""


@pytest.mark.parametrize("year", [2023, 2024, 2025, 2026])
def test_finished_seasons_keep_the_original_rule(year):
    assert [points_for(age, year) for age in range(126)] == [150 - age for age in range(126)]


def test_2027_uses_the_odds_capped_rule():
    assert rule_for(2027) is ODDS_CAPPED


def test_odds_capped_points_are_frozen():
    ages = (0, 53, 54, 60, 65, 70, 75, 80, 85, 90, 95, 100)
    assert [ODDS_CAPPED.points[age] for age in ages] == [
        150, 150, 145, 112, 94, 79, 64, 50, 38, 29, 23, 18
    ]
    assert len(ODDS_CAPPED.points) == 101
    assert list(ODDS_CAPPED.points) == sorted(ODDS_CAPPED.points, reverse=True)


def test_a_rule_applies_until_the_next_one_starts():
    with patch.dict(scoring.RULES, {2023: ORIGINAL, 2030: ODDS_CAPPED}, clear=True):
        assert rule_for(2029) is ORIGINAL
        assert rule_for(2030) is ODDS_CAPPED
        assert rule_for(2035) is ODDS_CAPPED
        assert points_for(110, 2030) == 18  # older than the table


def test_years_before_the_game_use_the_first_rule():
    assert rule_for(2000) is ORIGINAL


def test_endpoint_returns_the_seasons_table():
    with patch("src.routers.deadpool.rule_for", return_value=ODDS_CAPPED):
        body = TestClient(app).get("/api/v1/deadpool/scoring?year=2030").json()
    assert (body["year"], body["rule"]) == (2030, "odds-capped")
    assert body["points"][80] == {"age": 80, "points": 50}
