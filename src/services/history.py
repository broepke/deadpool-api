"""All-time standings, and which ages have paid off, across every season."""
from collections import defaultdict
from datetime import date
from typing import Any, Dict, Optional

from ..utils.caching import reporting_cache
from ..utils.dynamodb import DynamoDBClient
from ..utils.scoring import points_for
from ..utils.season import current_year

FIRST_SEASON = 2023

# (label, youngest age, oldest age)
AGE_BANDS = [
    ("Under 50", 0, 49),
    ("50s", 50, 59),
    ("60s", 60, 69),
    ("70s", 70, 79),
    ("80s", 80, 89),
    ("90+", 90, 200),
]


def _age_band(birth_date: Optional[str], year: int) -> Optional[str]:
    """The band a person was in when the season started, if known."""
    try:
        born = date.fromisoformat(birth_date or "")
    except ValueError:
        return None
    # On January 1st only people born on January 1st have had their birthday
    age = max(0, year - born.year - ((born.month, born.day) > (1, 1)))
    return next(label for label, low, high in AGE_BANDS if low <= age <= high)


class HistoryService:
    def __init__(self, db_client: DynamoDBClient):
        self.db = db_client

    async def get_history(self) -> Dict[str, Any]:
        this_year = current_year()
        return await reporting_cache.get_or_compute(
            f"history_{this_year}", lambda: self._compute(this_year)
        )

    async def _compute(self, this_year: int) -> Dict[str, Any]:
        years = list(range(FIRST_SEASON, this_year + 1))
        entrants = {
            year: {p["id"]: p["name"] for p in await self.db.get_players(year)}
            for year in years
        }
        names = {pid: name for players in entrants.values() for pid, name in players.items()}
        all_picks = await self.db.batch_get_player_picks(list(names))  # every season
        people = await self.db.batch_get_people(
            list({pick["person_id"] for picks in all_picks.values() for pick in picks})
        )

        scores = {year: {pid: 0 for pid in entrants[year]} for year in years}
        hits = defaultdict(int)
        bands = {
            label: {"label": label, "picks": 0, "deaths": 0, "points": 0, "current_picks": 0}
            for label, _, _ in AGE_BANDS
        }
        unknown_age = 0

        for player_id, picks in all_picks.items():
            for pick in picks:
                year, person = pick["year"], people.get(pick["person_id"])
                if person is None or player_id not in scores.get(year, {}):
                    continue
                metadata = person["metadata"]
                points = 0
                if (metadata.get("DeathDate") or "").startswith(f"{year}-"):
                    points = points_for(metadata.get("Age", 0), year)
                    scores[year][player_id] += points
                    hits[player_id] += 1

                label = _age_band(metadata.get("BirthDate"), year)
                if year == this_year:
                    # Unfinished, so it would drag down the hit rates
                    if label:
                        bands[label]["current_picks"] += 1
                elif label:
                    bands[label]["picks"] += 1
                    bands[label]["deaths"] += points > 0
                    bands[label]["points"] += points
                else:
                    unknown_age += 1

        players = [
            self._summarize(pid, name, hits[pid], scores, this_year)
            for pid, name in names.items()
        ]
        players.sort(key=lambda p: (-p["points"], p["player_name"]))
        return {
            "years": years,
            "current_year": this_year,
            "players": players,
            "ages": list(bands.values()),
            "unknown_age_picks": unknown_age,
        }

    @staticmethod
    def _summarize(player_id, name, hits, scores, this_year) -> Dict[str, Any]:
        seasons = [
            {
                "year": year,
                "score": totals[player_id],
                # Tied players share a rank
                "rank": 1 + sum(t > totals[player_id] for t in totals.values()),
            }
            for year, totals in scores.items() if player_id in totals
        ]
        finished = [s for s in seasons if s["year"] < this_year]
        return {
            "player_id": player_id,
            "player_name": name,
            "points": sum(s["score"] for s in seasons),
            "hits": hits,
            "wins": sum(s["rank"] == 1 and s["score"] > 0 for s in finished),
            "average": (
                round(sum(s["score"] for s in finished) / len(finished)) if finished else None
            ),
            "seasons": seasons,
        }
