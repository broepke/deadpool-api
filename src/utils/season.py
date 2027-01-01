"""The single definition of "the current season year"."""
from datetime import datetime
from zoneinfo import ZoneInfo

# Lambda's clock is UTC. Seasons flip at midnight Eastern so the new year does
# not start on the evening of December 31st for players. Keep in sync with
# deadpool-frontend/src/utils/seasonUtils.ts.
SEASON_TIMEZONE = ZoneInfo("America/New_York")


def current_year() -> int:
    """Return the year of the season currently being played."""
    return datetime.now(SEASON_TIMEZONE).year
