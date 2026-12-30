import { useEffect, useState } from "react";
import { createItinerary, loadItinerary } from "./api";
import { formatDate } from "./format";
import { recentTrips, rememberTrip } from "./recent";
import TripForm from "./TripForm";
import TripView from "./TripView";
import type { Itinerary, TripRequest } from "./types";

const tripInUrl = () => new URLSearchParams(location.search).get("trip");
const short: Intl.DateTimeFormatOptions = { month: "short", day: "numeric" };

export default function App() {
  const [trip, setTrip] = useState<Itinerary | null>(null);
  const [request, setRequest] = useState<TripRequest | null>(null);
  const [tripId, setTripId] = useState(tripInUrl);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const onBack = () => { setTripId(tripInUrl()); setTrip(null); setError(null); };
    addEventListener("popstate", onBack);
    return () => removeEventListener("popstate", onBack);
  }, []);

  // Opens the saved trip named in the address, unless it was just planned.
  useEffect(() => {
    if (!tripId || trip) return;
    const abort = new AbortController();
    loadItinerary(tripId, abort.signal).then(
      (saved) => { rememberTrip(saved); setRequest(saved.request); setTrip(saved); },
      (e: Error) => {
        if (abort.signal.aborted) return;
        setError(e.message);
        setTripId(null);
      },
    );
    return () => abort.abort();
  }, [tripId, trip]);

  async function plan(next: TripRequest) {
    setRequest(next);
    setBusy(true);
    setError(null);
    try {
      const planned = await createItinerary(next);
      rememberTrip(planned);
      history.pushState(null, "", planned.id ? `?trip=${planned.id}` : location.pathname);
      setTripId(planned.id);
      setTrip(planned);
      window.scrollTo(0, 0);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function edit() {
    history.pushState(null, "", location.pathname);
    setTripId(null);
    setTrip(null);
    window.scrollTo(0, 0);
  }

  if (trip) return <TripView trip={trip} onEdit={edit} />;
  if (tripId) return <p role="status" className="px-4 py-20 text-center text-lg text-soft">Opening your trip…</p>;

  const recent = recentTrips();
  return (
    <main className="mx-auto grid max-w-6xl gap-10 px-4 py-10 sm:px-8 lg:grid-cols-[2fr_3fr] lg:gap-16 lg:py-20">
      <div>
        <h1 className="text-5xl font-extrabold sm:text-6xl">Where are you headed?</h1>
        <p className="mt-5 max-w-prose text-lg text-soft">
          Pick your cities, dates and interests. You'll get a day-by-day plan with well-known sights grouped by
          neighborhood, the weather, and places to eat close by.
        </p>
        {recent.length > 0 && (
          <section className="mt-8">
            <h2 className="mb-2 text-xl font-bold">Your recent trips</h2>
            <ul>
              {recent.map((t) => (
                <li key={t.id} className="border-t border-line">
                  <a href={`?trip=${t.id}`} className="block py-3 hover:underline">
                    <span className="font-semibold">{t.title}</span>
                    <span className="block text-sm text-soft">{formatDate(t.start, short)} to {formatDate(t.end, { ...short, year: "numeric" })}</span>
                  </a>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
      <TripForm initial={request} busy={busy} error={error} onSubmit={plan} />
    </main>
  );
}
