"""Runs the real API against a real PostgreSQL. Point TEST_DATABASE_URL at an empty database."""

import os
from datetime import date, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import db, main, planner
from app.models import Itinerary

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")

BOSTON = {"name": "Boston", "lat": 42.36, "lon": -71.06}
START = date.today() + timedelta(days=5)
TRIP = {"origin": BOSTON, "stops": [BOSTON], "start_date": str(START), "end_date": str(START),
        "travelers": 1, "budget": "low", "interests": ["museums"]}


@pytest.fixture
def api(monkeypatch):
    async def plan(client, req):
        return Itinerary(request=req, stops=[], local_transport_usd=0)

    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setattr(planner, "plan_trip", plan)
    with TestClient(main.app) as client:
        yield client


def test_a_planned_trip_can_be_opened_again(api):
    planned = api.post("/api/itineraries", json=TRIP).json()
    assert planned["id"] and api.get(f"/api/itineraries/{planned['id']}").json() == planned


def test_a_saved_trip_still_opens_after_its_dates_pass(api):
    trip_id = api.post("/api/itineraries", json=TRIP).json()["id"]
    with psycopg.connect(URL) as conn:
        conn.execute("""UPDATE trips SET itinerary =
            jsonb_set(itinerary, '{request,start_date}', '"2020-01-01"') WHERE id = %s""", (trip_id,))
    opened = api.get(f"/api/itineraries/{trip_id}")
    assert opened.status_code == 200 and opened.json()["request"]["start_date"] == "2020-01-01"


def test_unknown_and_malformed_ids(api):
    assert api.get("/api/itineraries/00000000-0000-0000-0000-000000000000").status_code == 404
    assert api.get("/api/itineraries/nope").status_code == 422


def test_a_database_failure_still_returns_the_plan(api, monkeypatch):
    async def fail(*_):
        raise db.DatabaseUnavailable()

    monkeypatch.setattr(db, "_fetch", fail)
    planned = api.post("/api/itineraries", json=TRIP)
    assert planned.status_code == 200 and planned.json()["id"] is None and planned.json()["warnings"]
    assert api.get("/api/itineraries/00000000-0000-0000-0000-000000000000").status_code == 503


def test_cache_round_trip_and_age(api):
    api.portal.call(db.cache_put, {"t:1": [{"a": None}], "t:2": {"b": "é"}})
    with psycopg.connect(URL) as conn:
        conn.execute("UPDATE place_cache SET fetched_at = now() - interval '8 days' WHERE key = 't:2'")
    saved = api.portal.call(db.cache_get, ["t:1", "t:2", "t:3"])
    assert saved == {"t:1": ([{"a": None}], True), "t:2": ({"b": "é"}, False)}
