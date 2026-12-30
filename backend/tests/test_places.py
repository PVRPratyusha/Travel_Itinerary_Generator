import asyncio
import re

import httpx
import pytest

from app import db, places
from app.models import City


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(places, "RETRY_DELAY_S", 0)
    monkeypatch.delenv("OVERPASS_URL", raising=False)


@pytest.fixture(autouse=True)
def cache(monkeypatch):
    """Stands in for the database: key -> (value, is_fresh)."""
    saved = {}

    async def get(keys):
        return {k: saved[k] for k in keys if k in saved}

    async def put(values):
        saved.update({k: (v, True) for k, v in values.items()})

    monkeypatch.setattr(db, "cache_get", get)
    monkeypatch.setattr(db, "cache_put", put)
    return saved


def run(handler, searches):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await places._overpass(c, searches)
    return asyncio.run(go())


def test_bundled_searches_are_split_apart_including_empty_ones():
    node = {"type": "node", "id": 1}
    body = {"elements": [{"type": "count"}, node, {"type": "count"}, {"type": "count"}, node, node]}
    groups = run(lambda _: httpx.Response(200, json=body), [("a", 1), ("b", 1), ("c", 1)])
    assert [len(g) for g in groups] == [1, 0, 2]


def test_second_server_is_used_when_the_first_fails():
    def handler(req):
        first = req.url.host == "overpass-api.de"
        return httpx.Response(429) if first else httpx.Response(200, json={"elements": [{"type": "count"}]})
    assert run(handler, [("a", 1)]) == [[]]


def test_a_custom_server_replaces_the_public_ones(monkeypatch):
    monkeypatch.setenv("OVERPASS_URL", "https://osm.example/api")
    hosts = []

    def handler(req):
        hosts.append(req.url.host)
        return httpx.Response(200, json={"elements": [{"type": "count"}]})

    run(handler, [("a", 1)])
    assert hosts == ["osm.example"]


def test_only_new_searches_are_sent(cache):
    sent = []

    def handler(req):
        sent.append(req.content.decode())
        return httpx.Response(200, json={"elements": [{"type": "count"}, {"type": "node", "id": len(sent)}]})

    run(handler, [("aaa", 1)])
    assert run(handler, [("bbb", 1), ("aaa", 1)]) == [[{"type": "node", "id": 2}], [{"type": "node", "id": 1}]]
    assert len(sent) == 2 and "aaa" not in sent[1]


def test_old_results_are_refreshed_but_still_used_when_the_servers_are_down(cache):
    cache["osm:1:a"] = ([{"id": "old"}], False)
    assert run(lambda _: httpx.Response(504), [("a", 1), ("b", 1)]) == [[{"id": "old"}], None]
    assert run(lambda _: httpx.Response(200, json={"elements": [{"type": "count"}]}), [("a", 1)]) == [[]]


def test_an_error_is_not_mistaken_for_no_results(cache):
    body = {"elements": [], "remark": "runtime error: Query timed out"}
    assert run(lambda _: httpx.Response(200, json=body), [("a", 1)]) == [None]
    assert not cache


def test_missing_restaurants_are_reported_but_saved_stays_are_kept(cache):
    city = City(name="X", lat=0, lon=0)
    hotel = {"type": "node", "id": 1, "lat": 0, "lon": 0, "tags": {"name": "Inn", "tourism": "hotel"}}
    sight = places._to_place({**hotel, "id": 2})

    async def go(handler):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await places.find_food_and_stays(c, city, [sight], city, "high")

    up = {"elements": [{"type": "count"}, hotel, {"type": "count"}]}
    assert asyncio.run(go(lambda _: httpx.Response(200, json=up)))[2] is True
    del cache[next(k for k in cache if "restaurant" in k)]
    food, stays, is_complete = asyncio.run(go(lambda _: httpx.Response(504)))
    assert (food, [s.name for s in stays], is_complete) == ([], ["Inn"], False)


def test_unsafe_website_links_are_dropped():
    el = {"type": "node", "id": 1, "lat": 0, "lon": 0, "tags": {"name": "X", "website": "javascript:alert(1)"}}
    assert places._to_place(el).website is None
    el["tags"]["website"] = "example.org"
    assert places._to_place(el).website == "https://example.org"


def test_ranking_is_split_into_parts_and_a_failure_is_reported():
    sizes = []

    def handler(req):
        ids = re.findall(r"wd%3A(Q\d+)", req.content.decode())
        sizes.append(len(ids))
        if len(ids) < 250:
            return httpx.Response(429)
        rows = [{"item": {"value": f"http://www.wikidata.org/entity/{i}"}, "links": {"value": "3"}} for i in ids]
        return httpx.Response(200, json={"results": {"bindings": rows}})

    async def go(count):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await places._fame(c, {f"Q{i}" for i in range(count)})

    assert len(asyncio.run(go(500))) == 500 and sizes == [250, 250]
    with pytest.raises(places.RankingUnavailable):
        asyncio.run(go(510))
