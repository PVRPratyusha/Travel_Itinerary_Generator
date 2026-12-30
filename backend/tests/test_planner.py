import asyncio
import json
from datetime import date, timedelta

import httpx
import pytest
from pydantic import ValidationError

from app import planner, weather, writer
from app.models import City, DayPlan, Itinerary, Place, StopPlan, TripRequest

BOSTON = City(name="Boston", region="Massachusetts", country="United States", lat=42.36, lon=-71.06)
NYC = City(name="New York", region="New York", country="United States", lat=40.71, lon=-74.0)


def place(name, lat=42.36, lon=-71.06, kind="museum"):
    return Place(id=name, name=name, kind=kind, lat=lat, lon=lon)


def request(**changes):
    start = date.today() + timedelta(days=5)
    return TripRequest(**{**dict(origin=NYC, stops=[BOSTON], start_date=start, end_date=start + timedelta(days=1),
                                 travelers=2, budget="medium", interests=["museums"]), **changes})


def test_days_are_shared_and_none_lost():
    assert planner.split_days(7, 3) == [3, 2, 2]
    assert planner.split_days(3, 3) == [1, 1, 1]


def test_interests_take_turns_and_duplicates_are_dropped():
    ranked = {"museums": [place("A"), place("B"), place("C")], "history": [place("a"), place("D")]}
    assert [p.name for p in planner.merge_interests(ranked, 3)] == ["A", "B", "D"]


def test_same_sight_under_two_names_appears_once():
    a, b = place("Imperial Palace"), place("Tokyo Imperial Palace")
    a.wikidata = b.wikidata = "Q1"
    assert planner.merge_interests({"history": [a], "museums": [b]}, 5) == [a]


def test_a_far_sight_is_skipped_for_a_good_one_close_by():
    sights = [place("Top"), place("Far", 42.46), place("Near", 42.361), place("Near2", 42.362)]
    assert [p.name for p in planner.group_by_day(sights, 1)[0]] == ["Top", "Near", "Near2"]


def test_nearby_sights_share_a_day():
    sights = [place("N1", 42.40), place("S1", 42.30), place("N2", 42.401), place("S2", 42.301)]
    assert [{p.name for p in g} for g in planner.group_by_day(sights, 2)] == [{"N1", "N2"}, {"S1", "S2"}]


def test_too_few_sights_never_invents_any():
    groups = planner.group_by_day([place("Only")], 3)
    assert [len(g) for g in groups] == [1, 0, 0]


def test_leg_modes_depend_on_distance_and_budget():
    here = place("x")
    assert planner.make_leg(here, place("y", 42.365), "high", 2).mode == "Walk"
    assert planner.make_leg(here, place("y", 42.40), "low", 3).cost_usd == 8.25
    small, big = (planner.make_leg(here, place("y", 42.40), "high", n) for n in (4, 5))
    assert small.mode == "Taxi" and big.cost_usd == pytest.approx(2 * small.cost_usd, abs=0.02)


def test_restaurants_vary_and_do_not_repeat_across_days():
    options = [place("P1", kind="pizza"), place("P2", kind="pizza"), place("T", kind="thai"),
               place("F", kind="french"), place("Far", lat=43.0, kind="greek")]
    used = set()
    assert [r.name for r in planner.pick_restaurants(options, [place("s")], used)] == ["P1", "T", "F"]
    assert [r.name for r in planner.pick_restaurants(options, [place("s")], used)] == ["P2"]


@pytest.mark.parametrize("changes", [
    {"end_date": date.today() + timedelta(days=60)},
    {"end_date": date.today()},
    {"start_date": date.today() - timedelta(days=9)},
    {"stops": [BOSTON, NYC, BOSTON]},
    {"interests": []},
])
def test_bad_requests_are_rejected(changes):
    with pytest.raises(ValidationError):
        request(**changes)


def test_far_dates_use_last_years_weather_and_say_so():
    asked = []

    def handler(req):
        asked.append(req.url)
        p = req.url.params
        start, end = date.fromisoformat(p["start_date"]), date.fromisoformat(p["end_date"])
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        daily = {f: [1] * len(days) for f in p["daily"].split(",")}
        return httpx.Response(200, json={"daily": {**daily, "time": [d.isoformat() for d in days]}})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            soon, far = date.today() + timedelta(days=2), date.today() + timedelta(days=100)
            got = await weather.get_weather(c, BOSTON, [soon, far])
            return got[soon].source, got[far].source

    assert asyncio.run(run()) == ("forecast", "typical")
    assert {u.host for u in asked} == {"api.open-meteo.com", "archive-api.open-meteo.com"}


def trip():
    req = request()
    return Itinerary(request=req, local_transport_usd=0, stops=[StopPlan(
        city=BOSTON, arrive_from="New York", distance_km=300, suggested_mode="Drive or train", stays=[],
        days=[DayPlan(day=1, date=req.start_date, city="Boston", sights=[place("A")], legs=[], restaurants=[])])])


def write(response, monkeypatch, key="test-key"):
    monkeypatch.setenv("GEMINI_API_KEY", key)
    t = trip()

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response)) as c:
            await writer.add_notes(c, t)

    asyncio.run(run())
    return t


def test_notes_are_merged(monkeypatch):
    notes = {"overview": "Hi", "days": [{"day": 1, "title": "T", "notes": "N"}], "tips": ["Pack a coat"]}
    body = {"steps": [{"type": "thought"}, {"type": "model_output",
                                            "content": [{"type": "text", "text": json.dumps(notes)}]}]}
    t = write(httpx.Response(200, json=body), monkeypatch)
    assert (t.ai_status, t.overview, t.stops[0].days[0].title) == ("ok", "Hi", "T")


@pytest.mark.parametrize("response", [
    httpx.Response(403, json={}), httpx.Response(200, json={"steps": []}), httpx.Response(200, text="oops")])
def test_failed_notes_keep_the_plan(response, monkeypatch):
    t = write(response, monkeypatch)
    assert t.ai_status == "failed" and t.stops[0].days[0].sights


def test_no_key_means_no_call(monkeypatch):
    assert write(httpx.Response(500), monkeypatch, key="").ai_status == "off"
