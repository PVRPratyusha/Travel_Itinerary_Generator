"""Turns a trip request into a day-by-day plan."""

import asyncio
import logging
from datetime import timedelta
from itertools import zip_longest
from math import ceil
from types import SimpleNamespace

import httpx

from . import places, weather
from .geo import distance_m
from .models import City, DayPlan, Itinerary, Leg, Place, StopPlan, TripRequest

log = logging.getLogger(__name__)

SIGHTS_PER_DAY = 3
RESTAURANTS_PER_DAY = 3
RANK_PENALTY_M = 150
STREET_FACTOR = 1.3  # streets are longer than straight lines


def split_days(total: int, stops: int) -> list[int]:
    """Share days evenly; earlier stops get the remainder."""
    base, extra = divmod(total, stops)
    return [base + (i < extra) for i in range(stops)]


def merge_interests(ranked: dict[str, list[Place]], count: int) -> list[Place]:
    """Best sights first, taking turns between interests so no single one fills the trip."""
    picked: list[Place] = []
    seen: set[str] = set()
    for row in zip_longest(*ranked.values()):
        for place in row:
            if place is None:
                continue
            keys = {place.name.casefold(), place.wikidata or place.id}
            if keys & seen:
                continue
            seen |= keys
            picked.append(place)
            if len(picked) == count:
                return picked
    return picked


def group_by_day(candidates: list[Place], days: int) -> list[list[Place]]:
    """Start each day at the best remaining sight, then add good ones close by.

    `candidates` is ordered best first and may hold more than will be used, which
    lets a day skip a slightly better sight on the far side of town.
    """
    remaining = list(enumerate(candidates))
    groups: list[list[Place]] = []
    for day in range(days):
        # Spread sights evenly when there are fewer than SIGHTS_PER_DAY each.
        size = min(SIGHTS_PER_DAY, ceil(len(remaining) / (days - day)))
        group: list[Place] = []
        while len(group) < size:
            if group:
                # Each place down the ranking costs as much as RANK_PENALTY_M of travel.
                best = min(remaining, key=lambda rp: distance_m(group[-1], rp[1]) + rp[0] * RANK_PENALTY_M)
            else:
                best = remaining[0]
            remaining.remove(best)
            group.append(best[1])
        groups.append(group)
    return groups


def make_leg(a, b, budget: str, travelers: int) -> Leg:
    """Estimate one hop. Costs are rough and cover the whole group."""
    metres = distance_m(a, b) * STREET_FACTOR
    km = metres / 1000
    walk_limit = {"low": 2.5, "medium": 1.8, "high": 1.2}[budget]
    if km <= walk_limit:
        mode, minutes, cost = "Walk", km / 4.8 * 60, 0.0
    elif budget == "high" or (budget == "medium" and km > 8):
        cars = ceil(travelers / 4)
        mode, minutes, cost = "Taxi", 5 + km / 25 * 60, cars * (4 + 1.8 * km)
    else:
        mode, minutes, cost = "Public transit", 8 + km / 18 * 60, travelers * 2.75
    return Leg(mode=mode, minutes=max(1, round(minutes)), distance_m=round(metres), cost_usd=round(cost, 2))


def intercity_mode(km: float) -> str:
    return "Drive or train" if km < 500 else "Fly"


def pick_restaurants(options: list[Place], sights: list[Place], used: set[str]) -> list[Place]:
    """Closest unused restaurants to the day's sights, with different cuisines where possible."""
    if not sights:
        return []
    near = []
    for r in options:
        d = min(distance_m(r, s) for s in sights)
        if d <= 1000 and r.name.casefold() not in used:
            near.append(r.model_copy(update={"distance_m": round(d)}))
    near.sort(key=lambda r: r.distance_m)

    chosen: list[Place] = []
    for allow_repeat_cuisine in (False, True):
        for r in near:
            if len(chosen) == RESTAURANTS_PER_DAY:
                break
            names = {c.name.casefold() for c in chosen}
            repeat = r.kind in {c.kind for c in chosen}
            if r.name.casefold() not in names and (allow_repeat_cuisine or not repeat):
                chosen.append(r)
    used.update(r.name.casefold() for r in chosen)
    return chosen


async def _plan_stop(client, req: TripRequest, city: City, previous: City, dates: list, first_day: int):
    warnings: list[str] = []

    async def forecast_or_warning() -> dict:
        try:
            return await weather.get_weather(client, city, dates)
        except (httpx.HTTPError, KeyError, ValueError) as e:
            log.warning("Weather for %s failed: %s", city.name, e)
            warnings.append(f"Weather for {city.name} is unavailable right now.")
            return {}

    forecast, (ranked, is_ranked) = await asyncio.gather(
        forecast_or_warning(),
        places.find_sights(client, city, req.interests),
    )
    groups = group_by_day(merge_interests(ranked, len(dates) * SIGHTS_PER_DAY * 2), len(dates))
    sights = [s for g in groups for s in g]
    if not is_ranked:
        warnings.append(f"Couldn't rank sights in {city.name} by popularity, so famous ones may be missing. Try again shortly.")
    for interest, found in ranked.items():
        if not found:
            warnings.append(f"No {interest} found near {city.name}.")
    if len(sights) < len(dates):
        warnings.append(f"Few matches in {city.name}. Try adding interests or shortening the stay.")

    centre = SimpleNamespace(
        lat=sum(s.lat for s in sights) / len(sights), lon=sum(s.lon for s in sights) / len(sights)
    ) if sights else city
    restaurants, stays, is_complete = await places.find_food_and_stays(client, city, sights, centre, req.budget)
    if not is_complete:
        warnings.append(f"Some restaurants or places to stay in {city.name} couldn't be loaded. Try again in a minute.")

    used: set[str] = set()
    days = [
        DayPlan(
            day=first_day + i, date=d, city=city.name, weather=forecast.get(d), sights=group,
            legs=[make_leg(a, b, req.budget, req.travelers) for a, b in zip(group, group[1:])],
            restaurants=pick_restaurants(restaurants, group, used),
        )
        for i, (d, group) in enumerate(zip(dates, groups))
    ]
    km = distance_m(previous, city) / 1000
    stop = StopPlan(
        city=city, arrive_from=previous.name, distance_km=round(km), suggested_mode=intercity_mode(km),
        stays=stays, days=days,
    )
    return stop, warnings


async def plan_trip(client: httpx.AsyncClient, req: TripRequest) -> Itinerary:
    tasks, offset, previous = [], 0, req.origin
    for city, count in zip(req.stops, split_days(req.days, len(req.stops))):
        dates = [req.start_date + timedelta(days=offset + i) for i in range(count)]
        tasks.append(_plan_stop(client, req, city, previous, dates, offset + 1))
        offset += count
        previous = city
    results = await asyncio.gather(*tasks)
    return Itinerary(
        request=req,
        stops=[stop for stop, _ in results],
        local_transport_usd=round(sum(l.cost_usd for s, _ in results for d in s.days for l in d.legs), 2),
        warnings=[w for _, ws in results for w in ws],
    )
