"""City search and weather from Open-Meteo (no key needed)."""

from datetime import date, timedelta

import httpx

from .models import City, Weather

FORECAST_DAYS = 16

WMO = {
    0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Icy fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Light showers", 81: "Showers", 82: "Heavy showers", 85: "Snow showers", 86: "Heavy snow showers",
    95: "Thunderstorms", 96: "Thunderstorms, hail", 99: "Thunderstorms, hail",
}


async def search_cities(client: httpx.AsyncClient, query: str) -> list[City]:
    # The geocoder matches city names only, so "Miami, FL" is searched as "Miami"
    # and the rest is used to rank the matches.
    name, _, hint = (part.strip() for part in query.partition(","))
    r = await client.get(
        "https://geocoding-api.open-meteo.com/v1/search", params={"name": name, "count": 20 if hint else 8}
    )
    r.raise_for_status()
    found = [
        City(name=x["name"], region=x.get("admin1"), country=x.get("country"), lat=x["latitude"], lon=x["longitude"])
        for x in r.json().get("results", [])
        if x.get("feature_code", "").startswith("PPL")
    ]
    if hint:
        found.sort(key=lambda c: not _hint_matches(hint, c))
    return found[:8]


def _hint_matches(hint: str, city: City) -> bool:
    hint = hint.lower()
    for label in (city.region, city.country):
        if not label:
            continue
        label = label.lower()
        initials = "".join(word[0] for word in label.split())
        if label.startswith(hint) or hint == initials:
            return True
    return US_STATES.get(hint.upper(), "").lower() == (city.region or "").lower() != ""


US_STATES = dict(
    pair.split("=") for pair in (
        "AL=Alabama,AK=Alaska,AZ=Arizona,AR=Arkansas,CA=California,CO=Colorado,CT=Connecticut,DE=Delaware,"
        "FL=Florida,GA=Georgia,HI=Hawaii,ID=Idaho,IL=Illinois,IN=Indiana,IA=Iowa,KS=Kansas,KY=Kentucky,"
        "LA=Louisiana,ME=Maine,MD=Maryland,MA=Massachusetts,MI=Michigan,MN=Minnesota,MS=Mississippi,"
        "MO=Missouri,MT=Montana,NE=Nebraska,NV=Nevada,NH=New Hampshire,NJ=New Jersey,NM=New Mexico,"
        "NY=New York,NC=North Carolina,ND=North Dakota,OH=Ohio,OK=Oklahoma,OR=Oregon,PA=Pennsylvania,"
        "RI=Rhode Island,SC=South Carolina,SD=South Dakota,TN=Tennessee,TX=Texas,UT=Utah,VT=Vermont,"
        "VA=Virginia,WA=Washington,WV=West Virginia,WI=Wisconsin,WY=Wyoming"
    ).split(",")
)


async def get_weather(client: httpx.AsyncClient, city: City, days: list[date]) -> dict[date, Weather]:
    """Forecast where one exists; otherwise last year's reading, labelled "typical"."""
    last_forecast = date.today() + timedelta(days=FORECAST_DAYS - 2)
    soon = [d for d in days if d <= last_forecast]
    later = [d for d in days if d > last_forecast]
    result: dict[date, Weather] = {}

    if soon:
        rows = await _daily(client, "https://api.open-meteo.com/v1/forecast", city, soon[0], soon[-1],
                            ["precipitation_probability_max"])
        result.update({d: _to_weather(rows[d], "forecast") for d in soon if d in rows})
    if later:
        past = {d: _same_day_in_past(d) for d in later}
        rows = await _daily(client, "https://archive-api.open-meteo.com/v1/archive", city,
                            min(past.values()), max(past.values()), [])
        result.update({d: _to_weather(rows[p], "typical") for d, p in past.items() if p in rows})
    return result


def _same_day_in_past(d: date) -> date:
    # The archive lags by about a week.
    while d > date.today() - timedelta(days=8):
        try:
            d = d.replace(year=d.year - 1)
        except ValueError:  # 29 February
            d = d.replace(year=d.year - 1, day=28)
    return d


async def _daily(client, url: str, city: City, start: date, end: date, extra: list[str]) -> dict[date, dict]:
    fields = ["weather_code", "temperature_2m_max", "temperature_2m_min", *extra]
    r = await client.get(url, params={
        "latitude": city.lat, "longitude": city.lon, "daily": ",".join(fields), "timezone": "auto",
        "start_date": start.isoformat(), "end_date": end.isoformat(),
    })
    r.raise_for_status()
    daily = r.json()["daily"]
    rows = {date.fromisoformat(t): {f: daily[f][i] for f in fields} for i, t in enumerate(daily["time"])}
    return {d: row for d, row in rows.items() if row["temperature_2m_max"] is not None}


def _to_weather(row: dict, source: str) -> Weather:
    return Weather(
        high_c=row["temperature_2m_max"], low_c=row["temperature_2m_min"],
        summary=WMO.get(row["weather_code"], "Mixed"),
        rain_chance=row.get("precipitation_probability_max"), source=source,
    )
