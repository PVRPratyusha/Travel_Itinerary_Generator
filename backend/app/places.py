"""Sights, restaurants and stays from OpenStreetMap, ranked with Wikidata (no keys needed)."""

import asyncio
import logging
import os
from typing import Optional

import httpx

from . import db
from .geo import distance_m
from .models import City, Place

log = logging.getLogger(__name__)

# Tried in order; the main server often recovers after a moment.
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
RETRY_DELAY_S = 2
WIKIDATA_URL = "https://query.wikidata.org/sparql"
SIGHT_RADIUS_M = 12_000

# The public Overpass server allows two requests at a time per client.
_overpass_slots = asyncio.Semaphore(2)
_wikidata_slots = asyncio.Semaphore(3)

# Each interest maps to OSM filters. Requiring a Wikidata link keeps out unremarkable places.
INTEREST_FILTERS: dict[str, list[str]] = {
    "museums": ['["tourism"="museum"]["wikidata"]'],
    "history": ['["historic"~"^(monument|castle|fort|ruins|archaeological_site|building|ship|city_gate|palace)$"]["wikidata"]',
                '["tourism"="attraction"]["historic"]["wikidata"]'],
    "nature": ['["leisure"~"^(park|nature_reserve|garden)$"]["wikidata"]', '["natural"="peak"]["wikidata"]'],
    "beaches": ['["natural"="beach"]'],
    "culture": ['["amenity"~"^(theatre|arts_centre|concert_hall)$"]["wikidata"]', '["tourism"="gallery"]["wikidata"]',
                '["amenity"="place_of_worship"]["wikidata"]["tourism"]'],
    "architecture": ['["building"]["tourism"="attraction"]["wikidata"]', '["building"]["architect"]["wikidata"]',
                     '["man_made"~"^(tower|bridge)$"]["wikidata"]'],
    "shopping": ['["amenity"="marketplace"]', '["shop"~"^(mall|department_store)$"]["wikidata"]'],
    "nightlife": ['["amenity"~"^(nightclub|music_venue)$"]', '["amenity"~"^(bar|pub)$"]["wikidata"]'],
    "family": ['["tourism"~"^(zoo|aquarium|theme_park)$"]', '["leisure"="water_park"]'],
    "viewpoints": ['["tourism"="viewpoint"]', '["man_made"="tower"]["tourism"]["wikidata"]'],
}

KIND_KEYS = ("tourism", "historic", "leisure", "natural", "amenity", "shop", "man_made", "building")
VAGUE_KINDS = {"yes", "attraction", "building"}


class PlacesUnavailable(Exception):
    pass


class RankingUnavailable(Exception):
    pass


async def _overpass(client: httpx.AsyncClient, searches: list[tuple[str, int]]) -> list[Optional[list[dict]]]:
    """Results for each (body, limit) search, or None for one that is neither available nor saved.

    Each search is saved on its own, so trips with different interests share results.
    When the servers are down, saved results are used however old they are.
    """
    keys = [f"osm:{limit}:{body}" for body, limit in searches]
    saved = await db.cache_get(keys)
    needed = [i for i, key in enumerate(keys) if key not in saved or not saved[key][1]]
    results = {key: value for key, (value, _) in saved.items()}
    if needed:
        try:
            fetched = dict(zip((keys[i] for i in needed), await _request(client, [searches[i] for i in needed])))
            await db.cache_put(fetched)
            results |= fetched
        except PlacesUnavailable:
            log.warning("OpenStreetMap is down; %d of %d searches were saved earlier", len(saved), len(keys))
    return [results.get(key) for key in keys]


async def _request(client: httpx.AsyncClient, searches: list[tuple[str, int]]) -> list[list[dict]]:
    """Run several searches as one request, since the server counts requests.

    Each search is preceded by an "out count" marker so the results can be split apart again.
    """
    parts = "".join(f"({body})->.r;.r out count;.r out center tags {limit};" for body, limit in searches)
    query = f"[out:json][timeout:12];{parts}"
    error: Exception = PlacesUnavailable()
    custom = os.environ.get("OVERPASS_URL")
    for attempt, url in enumerate([custom, custom] if custom else OVERPASS_URLS):
        if attempt:
            await asyncio.sleep(RETRY_DELAY_S)
        try:
            async with _overpass_slots:
                r = await client.post(url, data={"data": query}, timeout=14)
            r.raise_for_status()
            data = r.json()
            if "error" in data.get("remark", ""):
                raise PlacesUnavailable(data["remark"])
            groups: list[list[dict]] = []
            for el in data["elements"]:
                if el["type"] == "count":
                    groups.append([])
                else:
                    groups[-1].append(el)
            if len(groups) != len(searches):
                raise PlacesUnavailable("incomplete answer")
            return groups
        except (httpx.HTTPError, ValueError, PlacesUnavailable) as e:
            log.warning("%s failed: %s %s", httpx.URL(url).host, type(e).__name__, e)
            error = e
    raise PlacesUnavailable("OpenStreetMap is unavailable") from error


def _to_place(el: dict, kind: Optional[str] = None) -> Place:
    tags = el["tags"]
    point = el.get("center", el)
    street = " ".join(t for t in (tags.get("addr:housenumber"), tags.get("addr:street")) if t)
    if kind is None:
        values = [tags[k] for k in KIND_KEYS if k in tags]
        kind = next((v for v in values if v not in VAGUE_KINDS), "attraction")
    website = tags.get("website") or tags.get("contact:website")
    if website and not website.startswith(("http://", "https://")):
        website = None if ":" in website else f"https://{website}"
    return Place(
        id=f"{el['type']}/{el['id']}", name=tags.get("name:en") or tags["name"],
        kind=kind.split(";")[0].replace("_", " "), lat=point["lat"], lon=point["lon"],
        address=", ".join(p for p in (street, tags.get("addr:city")) if p) if street else None,
        website=website, opening_hours=tags.get("opening_hours"),
    )


async def find_sights(
    client: httpx.AsyncClient, city: City, interests: list[str]
) -> tuple[dict[str, list[Place]], bool]:
    """Best-known sights per interest, most notable first, and whether that ranking worked."""
    around = f"(around:{SIGHT_RADIUS_M},{city.lat},{city.lon})"

    results = await _overpass(client, [
        ("".join(f'nwr["name"]{f}{around};' for f in INTEREST_FILTERS[i]), 1500) for i in interests
    ])
    if None in results:
        raise PlacesUnavailable("OpenStreetMap is unavailable")
    try:
        fame, is_ranked = await _fame(client, {e["tags"].get("wikidata") for els in results for e in els}), True
    except RankingUnavailable as e:
        log.warning("Wikidata ranking failed: %s", e)
        fame, is_ranked = {}, False

    ranked: dict[str, list[Place]] = {}
    for interest, elements in zip(interests, results):
        scored: dict[str, tuple[int, Place]] = {}
        for el in elements:
            info = fame.get(el["tags"].get("wikidata"), {})
            place = _to_place(el)
            place.interest = interest
            place.description = info.get("description")
            place.wikidata = el["tags"].get("wikidata")
            place.wikipedia = info.get("wikipedia")
            # One sight is often mapped several times; the shared Wikidata id ties those together.
            key = el["tags"].get("wikidata") or place.name.casefold()
            score = info.get("languages", 0)
            if key not in scored or score > scored[key][0]:
                scored[key] = (score, place)
        # Equal fame: prefer what is closer to the centre.
        ranked[interest] = [
            p for _, p in sorted(scored.values(), key=lambda sp: (-sp[0], distance_m(city, sp[1])))
        ]
    return ranked, is_ranked


async def _load_fame(client: httpx.AsyncClient, ids: list[str]) -> dict[str, dict]:
    query = """SELECT ?item ?links ?about ?article WHERE {
      VALUES ?item { %s }
      ?item wikibase:sitelinks ?links .
      OPTIONAL { ?item schema:description ?about . FILTER(LANG(?about) = "en") }
      OPTIONAL { ?article schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> }
    }""" % " ".join(f"wd:{i}" for i in ids)
    async with _wikidata_slots:
        r = await client.post(WIKIDATA_URL, data={"query": query, "format": "json"}, timeout=15)
    r.raise_for_status()
    fame = {}
    for row in r.json()["results"]["bindings"]:
        value = {k: v["value"] for k, v in row.items()}
        fame[value["item"].rsplit("/", 1)[1]] = {
            "languages": int(value["links"]), "description": value.get("about"), "wikipedia": value.get("article"),
        }
    await db.cache_put({f"wikidata:{i}": info for i, info in fame.items()})
    return fame


async def _fame(client: httpx.AsyncClient, ids: set) -> dict[str, dict]:
    """Number of Wikipedia-family pages about each item: a free measure of how well known it is."""
    ids = {i for i in ids if i and i.startswith("Q") and i[1:].isdigit()}
    saved = await db.cache_get([f"wikidata:{i}" for i in ids])
    # Fame barely changes, so a saved value is used whatever its age.
    fame = {key.removeprefix("wikidata:"): value for key, (value, _) in saved.items()}
    missing = sorted(ids - fame.keys())
    # Large cities have too many ids for one query. Finished parts stay saved even if another fails.
    parts = [missing[i:i + 250] for i in range(0, len(missing), 250)]
    for result in await asyncio.gather(*(_load_fame(client, part) for part in parts), return_exceptions=True):
        if isinstance(result, BaseException):
            raise RankingUnavailable(type(result).__name__) from result
        fame |= result
    return fame


async def find_food_and_stays(
    client: httpx.AsyncClient, city: City, sights: list[Place], center, budget: str
) -> tuple[list[Place], list[Place], bool]:
    """Sit-down restaurants near the sights (chains left out), three places to stay, and whether all loaded."""
    kinds = {"low": "hostel|guest_house|motel|hotel", "medium": "hotel|guest_house", "high": "hotel"}[budget]
    # Searched around the city, not the sights, so every trip there can share the saved result.
    hotels, *food = await _overpass(client, [
        (f'nwr["tourism"~"^({kinds})$"]["name"](around:5000,{city.lat},{city.lon});', 2000),
        *((f'nwr["amenity"="restaurant"]["name"]["cuisine"][!"brand"](around:900,{s.lat},{s.lon});', 300)
          for s in sights),
    ])
    restaurants = {p.id: p for els in food for p in (_to_place(e, kind=e["tags"]["cuisine"]) for e in els or [])}
    is_complete = hotels is not None and None not in food
    return list(restaurants.values()), _pick_stays(hotels or [], center, budget), is_complete


def _pick_stays(elements: list[dict], center, budget: str) -> list[Place]:
    """Closest to the middle of the sights. OSM has no prices, so stars stand in for budget."""

    def rank(el: dict):
        tags = el["tags"]
        digits = tags.get("stars", "")[:1]
        stars = int(digits) if digits.isdigit() else None
        if budget == "low":
            fit = 0 if tags["tourism"] != "hotel" else 2 if stars and stars > 3 else 1
        elif budget == "medium":
            fit = 0 if stars in (3, 4) else 1 if stars is None else 2
        else:
            fit = 0 if stars and stars >= 4 else 1 if stars is None else 2
        return fit, distance_m(center, _to_place(el))

    stays = []
    for el in sorted(elements, key=rank):
        place = _to_place(el)
        if any(s.name == place.name for s in stays):
            continue
        stars = el["tags"].get("stars")
        if stars:
            place.kind = f"{stars}-star {place.kind}"
        place.distance_m = round(distance_m(center, place))
        stays.append(place)
        if len(stays) == 3:
            break
    return stays
