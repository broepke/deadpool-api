"""Recording deaths by hand, for people the status checker can't track."""
from datetime import date, datetime
from typing import Any, Dict, Optional

from ..utils.dynamodb import DynamoDBClient
from ..utils.scoring import points_for, rule_for
from ..utils.season import SEASON_TIMEZONE, current_year
from .history import FIRST_SEASON


class DeathRecordError(ValueError):
    """The request can't be carried out; the message is safe to show."""


def _age_on(birth: date, day: date) -> int:
    return day.year - birth.year - ((day.month, day.day) < (birth.month, birth.day))


def _today() -> date:
    return datetime.now(SEASON_TIMEZONE).date()


class DeathRecorder:
    def __init__(self, db_client: DynamoDBClient):
        self.db = db_client

    async def get_overview(self) -> Dict[str, Any]:
        """Living picks this season, and deaths that were recorded by hand."""
        year = current_year()
        players = await self.db.get_players(year)
        names = {p["id"]: p["name"] for p in players}
        all_picks = await self.db.batch_get_player_picks(list(names), year)
        owners = {
            pick["person_id"]: names[player_id]
            for player_id, picks in all_picks.items() for pick in picks
        }
        people = await self.db.batch_get_people(list(owners))

        living = [
            {
                "person_id": person_id,
                "name": person["name"],
                "birth_date": person["metadata"].get("BirthDate"),
                # The status checker looks people up by their Wikidata ID
                "is_tracked": bool(person["metadata"].get("WikiID")),
                "player_name": owners[person_id],
            }
            for person_id, person in people.items()
            if "DeathDate" not in person["metadata"]
        ]
        living.sort(key=lambda p: p["name"])

        recorded = [
            {"person_id": p["id"], "name": p["name"], "death_date": p["metadata"]["DeathDate"]}
            for p in await self.db.get_people(status="deceased")
            if p["metadata"].get("DeathSource") == "manual"
        ]
        recorded.sort(key=lambda p: p["death_date"], reverse=True)
        return {
            "living": living,
            "recorded": recorded,
            # Points by age for each season, to preview a death before saving it
            "points": {y: list(rule_for(y).points) for y in range(FIRST_SEASON, year + 1)},
        }

    async def record(
        self, person_id: str, death_date: date, birth_date: Optional[date]
    ) -> Dict[str, Any]:
        """Save a death. The age is always derived, since it decides the score."""
        person = await self._get_person(person_id)
        metadata = person["metadata"]
        if "DeathDate" in metadata:
            raise DeathRecordError(
                f"{person['name']} is already recorded as having died on {metadata['DeathDate']}."
            )
        # A birth date we already hold wins over one typed in
        if metadata.get("BirthDate"):
            birth_date = date.fromisoformat(metadata["BirthDate"])
        if not birth_date:
            raise DeathRecordError("A birth date is needed to work out the score.")
        if death_date > _today():
            raise DeathRecordError("The death date can't be in the future.")
        if death_date < birth_date:
            raise DeathRecordError("The death date can't be before the birth date.")

        age = _age_on(birth_date, death_date)
        await self.db.record_death(
            person_id, death_date.isoformat(), birth_date.isoformat(), age
        )
        return {"name": person["name"], "age": age, "points": points_for(age, death_date.year)}

    async def undo(self, person_id: str) -> Dict[str, Any]:
        """Remove a death that was recorded by hand."""
        person = await self._get_person(person_id)
        metadata = person["metadata"]
        if metadata.get("DeathSource") != "manual":
            raise DeathRecordError("Only deaths recorded by hand can be undone.")
        age = _age_on(date.fromisoformat(metadata["BirthDate"]), _today())
        await self.db.clear_death(person_id, age)
        return {"name": person["name"]}

    async def _get_person(self, person_id: str) -> Dict[str, Any]:
        # Not get_person(), which falls back to partial ID matches
        person = (await self.db.batch_get_people([person_id])).get(person_id)
        if not person:
            raise DeathRecordError("Person not found.")
        return person
