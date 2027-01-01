"""Automatic new-season rollover.

The first API request of a new year copies the previous season forward:
- draft order: unchanged
- picks: every pick whose person was still alive when the new year began

It is safe to run repeatedly or concurrently: items are only written if they
don't already exist, and the completion marker is written last, so a run that
fails part way through is finished by a later request.
"""
from datetime import datetime
from typing import Any, Dict, Iterable, List

from botocore.exceptions import ClientError

from ..utils.dynamodb import DynamoDBClient
from ..utils.logging import cwlogger, Timer
from ..utils.season import current_year

# Seasons this Lambda instance knows are ready, to skip the marker lookup.
_ready_years = set()


async def ensure_current_season() -> None:
    """FastAPI dependency: make sure the current season has been set up.

    Never raises. A failed rollover is logged and retried on the next request.
    """
    year = current_year()
    if year in _ready_years:
        return
    try:
        if SeasonRollover(DynamoDBClient()).run(year):
            _ready_years.add(year)
    except Exception as e:
        cwlogger.error(
            "SEASON_ROLLOVER_ERROR",
            f"Season rollover to {year} failed; will retry on next request",
            error=e,
            data={"year": year},
        )


class SeasonRollover:
    """Copies one season's draft order and living picks into the next.

    Talks to the table directly because the DynamoDBClient read methods return
    empty results on error, which here would mean silently losing picks.
    """

    def __init__(self, db_client: DynamoDBClient):
        self.table = db_client.table
        self.dynamodb = db_client.dynamodb
        self.table_name = db_client.table_name

    def run(self, year: int) -> bool:
        """Roll the previous season into `year`. Returns True once it is done."""
        marker_key = {"PK": f"ROLLOVER#{year}", "SK": "METADATA"}
        if self.table.get_item(Key=marker_key, ConsistentRead=True).get("Item"):
            return True

        with Timer() as timer:
            previous = year - 1
            orders = self._query(f"YEAR#{previous}", "ORDER#")
            if not orders:
                cwlogger.warning(
                    "SEASON_ROLLOVER_SKIPPED",
                    f"No {previous} draft order to roll forward",
                    data={"year": year},
                )
                return False

            cwlogger.info(
                "SEASON_ROLLOVER_START",
                f"Rolling {previous} season into {year}",
                data={"year": year, "player_count": len(orders)},
            )

            # SK format: ORDER#{draft_order}#PLAYER#{player_id}
            player_ids = [order["SK"].split("#")[3] for order in orders]
            picks = [
                pick
                for player_id in player_ids
                for pick in self._query(f"PLAYER#{player_id}", f"PICK#{previous}#")
            ]
            death_dates = self._get_death_dates({self._person_id(p) for p in picks})

            # Someone who died on or after January 1st still counts for the new
            # season, even if the rollover runs after their death is recorded.
            season_start = f"{year}-01-01"
            living = [
                pick for pick in picks
                if death_dates.get(self._person_id(pick), season_start) >= season_start
            ]

            for pick in living:
                self._put_if_absent({
                    **pick,
                    "SK": f"PICK#{year}#{pick['SK'].split('#', 2)[2]}",
                    "Year": year,
                })

            # Leave alone anyone already given a position for the new season.
            already_ordered = {
                order["SK"].split("#")[3]
                for order in self._query(f"YEAR#{year}", "ORDER#")
            }
            for order, player_id in zip(orders, player_ids):
                if player_id not in already_ordered:
                    item = {**order, "PK": f"YEAR#{year}"}
                    if "Year" in item:
                        item["Year"] = year
                    self._put_if_absent(item)

            self.table.put_item(Item={
                **marker_key,
                "Type": "SeasonRollover",
                "CompletedAt": datetime.utcnow().isoformat(),
                "PlayerCount": len(player_ids),
                "PicksCarried": len(living),
                "PicksSkipped": len(picks) - len(living),
            })

            cwlogger.info(
                "SEASON_ROLLOVER_COMPLETE",
                f"Rolled {previous} season into {year}",
                data={
                    "year": year,
                    "player_count": len(player_ids),
                    "picks_carried": len(living),
                    "picks_skipped": len(picks) - len(living),
                    "elapsed_ms": timer.elapsed_ms,
                },
            )
            return True

    @staticmethod
    def _person_id(pick: Dict[str, Any]) -> str:
        return pick.get("PersonID") or pick["SK"].split("#", 2)[2]

    def _query(self, pk: str, sk_prefix: str) -> List[Dict[str, Any]]:
        params = {
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :sk)",
            "ExpressionAttributeValues": {":pk": pk, ":sk": sk_prefix},
            "ConsistentRead": True,
        }
        items = []
        while True:
            response = self.table.query(**params)
            items.extend(response.get("Items", []))
            if not response.get("LastEvaluatedKey"):
                return items
            params["ExclusiveStartKey"] = response["LastEvaluatedKey"]

    def _get_death_dates(self, person_ids: Iterable[str]) -> Dict[str, str]:
        """Return {person_id: DeathDate} for the people who have died."""
        keys = [{"PK": f"PERSON#{pid}", "SK": "DETAILS"} for pid in person_ids]
        death_dates = {}
        while keys:
            chunk, keys = keys[:100], keys[100:]
            response = self.dynamodb.batch_get_item(
                RequestItems={self.table_name: {"Keys": chunk, "ConsistentRead": True}}
            )
            for item in response["Responses"].get(self.table_name, []):
                if item.get("DeathDate"):
                    death_dates[item["PK"].split("#", 1)[1]] = item["DeathDate"]
            unprocessed = response.get("UnprocessedKeys", {}).get(self.table_name)
            if unprocessed:
                keys.extend(unprocessed["Keys"])
        return death_dates

    def _put_if_absent(self, item: Dict[str, Any]) -> None:
        try:
            self.table.put_item(
                Item=item, ConditionExpression="attribute_not_exists(PK)"
            )
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
