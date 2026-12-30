import type { Itinerary } from "./types";

export interface RecentTrip { id: string; title: string; start: string; end: string }

const KEY = "recent-trips";

// Browsers can block storage, for example in private windows. The list is then just empty.
export function recentTrips(): RecentTrip[] {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "[]");
  } catch {
    return [];
  }
}

export function rememberTrip(trip: Itinerary) {
  if (!trip.id) return;
  const entry: RecentTrip = {
    id: trip.id, title: trip.stops.map((s) => s.city.name).join(", then "),
    start: trip.request.start_date, end: trip.request.end_date,
  };
  try {
    localStorage.setItem(KEY, JSON.stringify([entry, ...recentTrips().filter((t) => t.id !== trip.id)].slice(0, 5)));
  } catch { /* the trip's link still works */ }
}
