import type { City, Itinerary, TripRequest } from "./types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new Error("Can't reach the server. Check that the API is running, then try again.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    // FastAPI sends a list for validation errors and a string for everything else.
    const message = Array.isArray(detail) ? detail[0]?.msg?.replace(/^Value error, /, "") : detail;
    throw new Error(message ?? "Something went wrong on the server. Try again in a minute.");
  }
  return response.json();
}

export const searchCities = (query: string, signal: AbortSignal) =>
  request<City[]>(`/api/cities?q=${encodeURIComponent(query)}`, { signal });

export const loadItinerary = (id: string, signal: AbortSignal) =>
  request<Itinerary>(`/api/itineraries/${encodeURIComponent(id)}`, { signal });

export const createItinerary = (trip: TripRequest) =>
  request<Itinerary>("/api/itineraries", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(trip),
  });
