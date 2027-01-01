"""Tests for the Wikipedia/Wikidata life status lookup."""
from unittest.mock import patch

import pytest

from ..services.life_status import look_up_person


def page(wiki_id):
    props = {"pageprops": {"wikibase_item": wiki_id}} if wiki_id else {"missing": ""}
    return {"query": {"pages": {"1": props}}}


def entity(instance_of="Q5", died=None):
    def claim(value):
        return [{"mainsnak": {"datavalue": {"value": value}}}]
    claims = {"P31": claim({"id": instance_of})}
    if died:
        claims["P570"] = claim({"time": died})
    return {"entities": {"Q1": {"claims": claims}}}


@pytest.mark.parametrize("responses, expected", [
    ([page("Q1"), entity(died="+2019-05-14T00:00:00Z")], {"wiki_id": "Q1", "death_year": 2019}),
    ([page("Q1"), entity(died="+2019-00-00T00:00:00Z")], {"wiki_id": "Q1", "death_year": 2019}),
    ([page("Q1"), entity()], {"wiki_id": "Q1", "death_year": None}),
    ([page("Q1"), entity(instance_of="Q4167410")], None),  # disambiguation page
    ([page(None)], None),
    (TimeoutError("slow"), None),
])
def test_look_up_person(responses, expected):
    with patch("src.services.life_status._get", side_effect=responses):
        assert look_up_person("Someone") == expected
