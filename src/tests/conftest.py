"""Shared test fixtures.

The reporting/picks services use module-global in-memory caches. Clear them
around every test so cached results from one test can't leak into another.
"""
from unittest.mock import patch

import pytest

from src.main import app
from src.services.rollover import ensure_current_season
from src.utils.caching import reporting_cache, next_drafter_cache
from src.utils.scoring import ORIGINAL


@pytest.fixture(autouse=True)
def clear_caches():
    reporting_cache._cache.clear()
    next_drafter_cache._cache.clear()
    yield
    reporting_cache._cache.clear()
    next_drafter_cache._cache.clear()


@pytest.fixture(autouse=True)
def skip_season_rollover():
    """Keep router tests off AWS: the rollover has its own tests."""
    app.dependency_overrides[ensure_current_season] = lambda: None
    yield
    app.dependency_overrides.pop(ensure_current_season, None)


@pytest.fixture(autouse=True)
def no_wikipedia():
    """Keep draft tests off the network; tests that need an answer set one."""
    with patch("src.routers.deadpool.look_up_person", return_value=None) as mock:
        yield mock


@pytest.fixture(autouse=True)
def original_scoring():
    """Keep tests that check points independent of which rule is in force."""
    with patch.dict("src.utils.scoring.RULES", {2023: ORIGINAL}, clear=True):
        yield
