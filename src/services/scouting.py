"""How strong each player's list looks for the rest of the season.

Estimates go only by age (see utils/mortality.py), so they are too low for
younger people who are known to be ill.
"""
from datetime import date, datetime
from math import prod
from typing import Any, Dict, List

from ..utils.caching import reporting_cache
from ..utils.dynamodb import DynamoDBClient
from ..utils.mortality import outlook
from ..utils.scoring import points_for
from ..utils.season import SEASON_TIMEZONE
from .reporting import ReportingService


def _today() -> date:
    return datetime.now(SEASON_TIMEZONE).date()


class ScoutingService:
    def __init__(self, db_client: DynamoDBClient):
        self.db = db_client

    async def get_scouting(self) -> Dict[str, Any]:
        today = _today()
        return await reporting_cache.get_or_compute(
            f"scouting_{today}", lambda: self._compute(today)
        )

    async def _compute(self, today: date) -> Dict[str, Any]:
        season = await ReportingService(self.db).get_season_report(today.year)
        standings = season["standings"]
        all_picks = await self.db.batch_get_player_picks(
            [s["player_id"] for s in standings], today.year
        )
        people = await self.db.batch_get_people(
            list({pick["person_id"] for picks in all_picks.values() for pick in picks})
        )

        players = []
        for standing in standings:
            picks = self._assess(all_picks.get(standing["player_id"], []), people, today)
            known = [p for p in picks if p["chance"] is not None]
            to_come = sum(p["expected_points"] for p in known)
            players.append({
                "player_id": standing["player_id"],
                "player_name": standing["player_name"],
                "score": standing["score"],
                "projected": standing["score"] + to_come,
                "hit_chance": 1 - prod(1 - p["chance"] for p in known),
                "average_age": sum(p["age"] for p in known) / len(known) if known else None,
                "picks": picks,
            })
        players.sort(key=lambda p: -p["projected"])
        return {"year": today.year, "players": players}

    @staticmethod
    def _assess(picks, people, today: date) -> List[Dict[str, Any]]:
        """Each living pick's odds, most valuable first."""
        season_end = date(today.year + 1, 1, 1)
        assessed = []
        for pick in picks:
            person = people.get(pick["person_id"])
            if person is None or person["metadata"].get("DeathDate"):
                continue
            row = {"person_id": pick["person_id"], "name": person["name"],
                   "age": None, "chance": None, "points": None, "expected_points": None}
            try:
                born = date.fromisoformat(person["metadata"].get("BirthDate") or "")
            except ValueError:
                pass  # without a birth date there is nothing to go on
            else:
                age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
                chance, expected = outlook(born, today, season_end)
                row.update(age=age, chance=chance, points=points_for(age, today.year),
                           expected_points=expected)
            assessed.append(row)
        assessed.sort(key=lambda p: (-(p["expected_points"] or 0), p["name"]))
        return assessed
