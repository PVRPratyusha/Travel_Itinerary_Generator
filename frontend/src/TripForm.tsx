import { useRef, useState, type FormEvent } from "react";
import CityInput from "./CityInput";
import { capitalize, isoInDays, parseDate, tripDays } from "./format";
import type { Budget, City, TripRequest } from "./types";

const INTERESTS = [
  "museums", "history", "nature", "beaches", "culture",
  "architecture", "shopping", "nightlife", "family", "viewpoints",
];
const BUDGETS: [Budget, string][] = [
  ["low", "Hostels, transit, longer walks"],
  ["medium", "Mid-range hotels, some taxis"],
  ["high", "4-star hotels, taxis"],
];
const MAX_STOPS = 5;
const MAX_DAYS = 21;
const MAX_INTERESTS = 5;

interface Props {
  initial: TripRequest | null;
  busy: boolean;
  error: string | null;
  onSubmit: (trip: TripRequest) => void;
}

export default function TripForm({ initial, busy, error, onSubmit }: Props) {
  const nextId = useRef(0);
  const newStop = (city: City | null) => ({ id: nextId.current++, city });

  const [origin, setOrigin] = useState<City | null>(initial?.origin ?? null);
  const [stops, setStops] = useState(() => (initial?.stops ?? [null]).map(newStop));
  const [start, setStart] = useState(initial?.start_date ?? isoInDays(7));
  const [end, setEnd] = useState(initial?.end_date ?? isoInDays(10));
  const [travelers, setTravelers] = useState(initial?.travelers ?? 2);
  const [budget, setBudget] = useState<Budget>(initial?.budget ?? "medium");
  const [interests, setInterests] = useState<string[]>(initial?.interests ?? ["museums", "history"]);
  const [tried, setTried] = useState(false);

  // Checked on every render, so a message goes away as soon as its problem is fixed.
  const cities = stops.map((s) => s.city);
  const days = start && end ? tripDays(start, end) : 0;
  const issue =
    !origin ? "Pick your starting city from the list." :
    cities.some((c) => !c) ? "Pick every destination from the list, or remove the empty ones." :
    days < 1 ? "Choose an end date on or after the start date." :
    days > MAX_DAYS ? `Trips can be up to ${MAX_DAYS} days. Yours is ${days}.` :
    days < cities.length ? `${cities.length} stops need at least ${cities.length} days.` :
    !interests.length ? "Pick at least one interest." : null;
  const message = (tried && issue) || error;

  function submit(e: FormEvent) {
    e.preventDefault();
    setTried(true);
    if (issue) return;
    onSubmit({
      origin: origin!, stops: cities as City[], start_date: start, end_date: end, travelers, budget, interests,
    });
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-8">
      <fieldset className="space-y-4">
        <legend className="sr-only">Route</legend>
        <CityInput label="Starting from" value={origin} onChange={setOrigin} placeholder="San Jose, CA" />
        {stops.map((stop, i) => (
          <div key={stop.id} className="flex items-end gap-2">
            <div className="min-w-0 flex-1">
              <CityInput
                label={stops.length === 1 ? "Going to" : `Stop ${i + 1}`}
                placeholder="Boston, MA"
                value={stop.city}
                onChange={(city) => setStops((all) => all.map((s) => (s.id === stop.id ? { ...s, city } : s)))}
              />
            </div>
            {stops.length > 1 && (
              <button type="button" aria-label={`Remove stop ${i + 1}`}
                className="min-h-11 rounded-md border border-[#a9b6c6] bg-white px-3 text-sm hover:bg-paper"
                onClick={() => setStops((all) => all.filter((s) => s.id !== stop.id))}>
                Remove
              </button>
            )}
          </div>
        ))}
        {stops.length < MAX_STOPS && (
          <button type="button" className="min-h-11 font-semibold text-route underline underline-offset-4"
            onClick={() => setStops((all) => [...all, newStop(null)])}>
            Add another stop
          </button>
        )}
      </fieldset>

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-[1fr_1fr_7rem]">
        <label className="text-sm font-semibold">Start date
          <input type="date" className="field mt-1 font-normal" min={isoInDays(0)} value={start}
            onChange={(e) => {
              const next = e.target.value;
              // Keep the trip length when the start moves.
              if (next && start && end) setEnd(isoInDays(Math.max(0, tripDays(start, end) - 1), parseDate(next)));
              setStart(next);
            }} />
        </label>
        <label className="text-sm font-semibold">End date
          <input type="date" className="field mt-1 font-normal" min={start} value={end}
            onChange={(e) => setEnd(e.target.value)} />
        </label>
        <label className="text-sm font-semibold">Travelers
          <select className="field mt-1 font-normal" value={travelers} onChange={(e) => setTravelers(+e.target.value)}>
            {Array.from({ length: 10 }, (_, i) => <option key={i}>{i + 1}</option>)}
          </select>
        </label>
      </div>

      <fieldset>
        <legend className="mb-2 text-sm font-semibold">Budget</legend>
        <div className="grid gap-2 sm:grid-cols-3">
          {BUDGETS.map(([value, hint]) => (
            <label key={value}
              className="cursor-pointer rounded-md border border-[#a9b6c6] bg-white p-3 has-checked:border-ink has-checked:bg-ink has-checked:text-white has-focus-visible:outline-3 has-focus-visible:outline-offset-2 has-focus-visible:outline-[#2f6fd0]">
              <input type="radio" name="budget" className="sr-only" checked={budget === value}
                onChange={() => setBudget(value)} />
              <span className="block font-semibold">{capitalize(value)}</span>
              <span className="text-sm opacity-80">{hint}</span>
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset>
        <legend className="mb-2 text-sm font-semibold">Interests <span className="font-normal text-soft">(up to {MAX_INTERESTS})</span></legend>
        <div className="flex flex-wrap gap-2">
          {INTERESTS.map((name) => {
            const on = interests.includes(name);
            return (
              <button key={name} type="button" aria-pressed={on} disabled={!on && interests.length >= MAX_INTERESTS}
                className="min-h-11 rounded-full border border-[#a9b6c6] bg-white px-4 disabled:cursor-not-allowed disabled:opacity-45 aria-pressed:border-ink aria-pressed:bg-ink aria-pressed:text-white"
                onClick={() => setInterests(on ? interests.filter((x) => x !== name) : [...interests, name])}>
                {capitalize(name)}
              </button>
            );
          })}
        </div>
      </fieldset>

      <div>
        {message && <p role="alert" className="mb-3 rounded-md bg-[#fbe9e6] p-3 text-[#8c2314]">{message}</p>}
        <button disabled={busy}
          className="min-h-12 w-full rounded-md bg-route px-6 text-lg font-semibold text-white hover:bg-[#ae2f1d] disabled:cursor-wait disabled:opacity-70">
          {busy ? "Planning your trip…" : "Plan my trip"}
        </button>
        <p role="status" className="mt-2 min-h-5 text-sm text-soft">
          {busy && "Looking up sights, weather and restaurants. This can take up to a minute."}
        </p>
      </div>
    </form>
  );
}
