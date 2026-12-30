export interface City {
  name: string;
  region?: string | null;
  country?: string | null;
  lat: number;
  lon: number;
}

export type Budget = "low" | "medium" | "high";

export interface TripRequest {
  origin: City;
  stops: City[];
  start_date: string;
  end_date: string;
  travelers: number;
  budget: Budget;
  interests: string[];
}

export interface Place {
  id: string;
  name: string;
  kind: string;
  lat: number;
  lon: number;
  address: string | null;
  description: string | null;
  website: string | null;
  wikipedia: string | null;
  opening_hours: string | null;
  distance_m: number | null;
}

export interface DayPlan {
  day: number;
  date: string;
  city: string;
  weather: {
    high_c: number;
    low_c: number;
    summary: string;
    rain_chance: number | null;
    source: "forecast" | "typical";
  } | null;
  sights: Place[];
  legs: { mode: string; minutes: number; distance_m: number; cost_usd: number }[];
  restaurants: Place[];
  title: string | null;
  notes: string | null;
}

export interface StopPlan {
  city: City;
  arrive_from: string;
  distance_km: number;
  suggested_mode: string;
  stays: Place[];
  days: DayPlan[];
}

export interface Itinerary {
  id: string | null;
  request: TripRequest;
  stops: StopPlan[];
  local_transport_usd: number;
  overview: string | null;
  tips: string[];
  ai_status: "ok" | "off" | "failed";
  warnings: string[];
}
