import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.staticfiles import StaticFiles

from . import db, planner, weather, writer
from .models import City, Itinerary, TripRequest
from .places import PlacesUnavailable

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Public OSM and Wikimedia servers require an identifying client name.
    # They also refuse connections now and then, so connecting is retried with a growing delay.
    async with httpx.AsyncClient(
        timeout=20, headers={"User-Agent": "travel-itinerary-app/2.0"},
        transport=httpx.AsyncHTTPTransport(retries=5),
    ) as client:
        app.state.http = client
        await db.connect()
        try:
            yield
        finally:
            await db.close()


app = FastAPI(title="Travel Itinerary API", version="2.0.0", lifespan=lifespan)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "ai_notes": bool(os.environ.get("GEMINI_API_KEY"))}


@app.get("/api/cities")
async def cities(request: Request, q: str = Query(min_length=2, max_length=100)) -> list[City]:
    try:
        return await weather.search_cities(request.app.state.http, q)
    except httpx.HTTPError as e:
        raise HTTPException(502, "City search is unavailable right now. Try again in a minute.") from e


@app.post("/api/itineraries")
async def create_itinerary(request: Request, trip: TripRequest) -> Itinerary:
    client = request.app.state.http
    try:
        plan = await planner.plan_trip(client, trip)
    except PlacesUnavailable as e:
        raise HTTPException(503, "The map data service is busy. Try again in a minute.") from e
    await writer.add_notes(client, plan)
    try:
        plan.id = await db.save_trip(plan.model_dump(mode="json", exclude={"id"}))
    except db.DatabaseUnavailable as e:
        log.warning("Saving the trip failed: %s", e)
        plan.warnings.append("This trip couldn't be saved. Print it if you want to keep it.")
    return plan


# No response model here: it would reject saved trips whose dates have passed.
@app.get("/api/itineraries/{trip_id}")
async def get_itinerary(trip_id: UUID) -> dict:
    try:
        trip = await db.load_trip(trip_id)
    except db.DatabaseUnavailable as e:
        raise HTTPException(503, "Saved trips are unavailable right now. Try again in a minute.") from e
    if trip is None:
        raise HTTPException(404, "This trip doesn't exist. Check the link, or plan a new one.")
    return trip


# After `npm run build`, the API also serves the website.
if (ROOT / "frontend" / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "frontend" / "dist", html=True))
