"""Request and response shapes shared by the whole API."""

from datetime import date, timedelta
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

Budget = Literal["low", "medium", "high"]
Interest = Literal[
    "museums", "history", "nature", "beaches", "culture",
    "architecture", "shopping", "nightlife", "family", "viewpoints",
]

MAX_DAYS = 21


class City(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    region: Optional[str] = Field(None, max_length=100)
    country: Optional[str] = Field(None, max_length=100)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class TripRequest(BaseModel):
    origin: City
    stops: list[City] = Field(min_length=1, max_length=5)
    start_date: date
    end_date: date
    travelers: int = Field(ge=1, le=10)
    budget: Budget
    interests: list[Interest] = Field(min_length=1, max_length=5)

    @property
    def days(self) -> int:
        return (self.end_date - self.start_date).days + 1

    @model_validator(mode="after")
    def check_dates(self):
        # One day of slack so "today" works in every timezone.
        if self.start_date < date.today() - timedelta(days=1):
            raise ValueError("Start date is in the past.")
        if self.end_date < self.start_date:
            raise ValueError("End date must be on or after the start date.")
        if self.days > MAX_DAYS:
            raise ValueError(f"Trips can be up to {MAX_DAYS} days.")
        if self.days < len(self.stops):
            raise ValueError("Allow at least one day per stop.")
        return self


class Place(BaseModel):
    id: str
    name: str
    kind: str
    lat: float
    lon: float
    address: Optional[str] = None
    description: Optional[str] = None
    website: Optional[str] = None
    wikidata: Optional[str] = None
    wikipedia: Optional[str] = None
    opening_hours: Optional[str] = None
    interest: Optional[str] = None
    distance_m: Optional[int] = None


class Weather(BaseModel):
    high_c: float
    low_c: float
    summary: str
    rain_chance: Optional[int] = None
    # "typical" means last year's reading for the same date, not a forecast.
    source: Literal["forecast", "typical"]


class Leg(BaseModel):
    """Estimated travel between two consecutive sights."""
    mode: str
    minutes: int
    distance_m: int
    cost_usd: float


class DayPlan(BaseModel):
    day: int
    date: date
    city: str
    weather: Optional[Weather] = None
    sights: list[Place]
    legs: list[Leg]
    restaurants: list[Place]
    title: Optional[str] = None
    notes: Optional[str] = None


class StopPlan(BaseModel):
    city: City
    arrive_from: str
    distance_km: int
    suggested_mode: str
    stays: list[Place]
    days: list[DayPlan]


class Itinerary(BaseModel):
    id: Optional[str] = None  # set once the trip is saved
    request: TripRequest
    stops: list[StopPlan]
    local_transport_usd: float
    overview: Optional[str] = None
    tips: list[str] = []
    ai_status: Literal["ok", "off", "failed"] = "off"
    warnings: list[str] = []
