"""Look up whether a named person is alive, using Wikipedia and Wikidata.

Follows the same name -> Wikipedia page -> Wikidata item path as the
deadpool-status checker, so a draft sees the death date the checker would
attach to the new person later.
"""
import json
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

from ..utils.logging import cwlogger

USER_AGENT = "deadpool-api/1.0"
TIMEOUT_SECONDS = 4
HUMAN = "Q5"


def _get(host: str, params: Dict[str, str]) -> Dict[str, Any]:
    url = f"https://{host}/w/api.php?" + urllib.parse.urlencode(
        {**params, "format": "json"}
    )
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return json.load(response)


def _values(entity: Dict[str, Any], prop: str) -> list:
    claims = entity.get("claims", {}).get(prop, [])
    values = [c.get("mainsnak", {}).get("datavalue", {}).get("value") for c in claims]
    return [v for v in values if v]


def look_up_person(name: str) -> Optional[Dict[str, Any]]:
    """Return {"wiki_id", "death_year"} for a person, or None if not known.

    `death_year` is None for someone alive. Never raises: if Wikipedia is slow
    or unavailable the answer is "not known", so drafting still works.
    """
    try:
        pages = _get("en.wikipedia.org", {
            "action": "query", "titles": name, "redirects": "1",
            "prop": "pageprops", "ppprop": "wikibase_item",
        }).get("query", {}).get("pages", {})
        wiki_id = next(
            (p["pageprops"]["wikibase_item"] for p in pages.values()
             if "pageprops" in p), None
        )
        if not wiki_id:
            return None

        entity = _get("www.wikidata.org", {
            "action": "wbgetentities", "ids": wiki_id, "props": "claims",
        })["entities"][wiki_id]
        # Skip disambiguation pages, TV shows, and so on
        if HUMAN not in [v.get("id") for v in _values(entity, "P31")]:
            return None

        # "+2019-05-14T00:00:00Z"; month and day can be unknown ("00")
        deaths = _values(entity, "P570")
        death_year = int(deaths[0]["time"][1:5]) if deaths else None
        return {"wiki_id": wiki_id, "death_year": death_year}
    except Exception as e:
        cwlogger.warning(
            "LIFE_STATUS_LOOKUP_FAILED",
            "Could not check whether person is alive",
            error=e,
            data={"person_name": name},
        )
        return None
