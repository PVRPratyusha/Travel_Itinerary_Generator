import { useMemo, useState } from "react";
import { capitalize, dayColor, formatDate, formatDistance, tripDays } from "./format";
import TripMap from "./TripMap";
import type { DayPlan, Itinerary, Place, StopPlan } from "./types";

function PlaceLink({ place }: { place: Place }) {
  const href = place.website ?? place.wikipedia
    ?? `https://www.openstreetmap.org/${place.id}`;
  return (
    <a href={href} target="_blank" rel="noreferrer" className="font-semibold underline decoration-line underline-offset-4 hover:decoration-ink">
      {place.name}
    </a>
  );
}

function Weather({ weather: w }: { weather: NonNullable<DayPlan["weather"]> }) {
  return (
    <p className="text-sm text-soft">
      {w.source === "typical" && "Same day last year: "}
      {w.summary}, {Math.round(w.high_c)}° / {Math.round(w.low_c)}°C
      {w.rain_chance != null && `, ${w.rain_chance}% chance of rain`}
    </p>
  );
}

function Day({ plan }: { plan: DayPlan }) {
  const color = dayColor(plan.day);
  return (
    <article className="day border-t border-line py-7">
      <header className="mb-5">
        <h3 className="text-2xl font-bold">
          <span style={{ color }}>Day {plan.day}</span>{plan.title && ` · ${plan.title}`}
        </h3>
        <p className="font-semibold">
          {formatDate(plan.date, { weekday: "long", month: "long", day: "numeric" })}
        </p>
        {plan.weather && <Weather weather={plan.weather} />}
        {plan.notes && <p className="mt-3 max-w-prose">{plan.notes}</p>}
      </header>

      {plan.sights.length === 0 && <p className="text-soft">No sights matched for this day. Keep it free, or add more interests.</p>}
      <ol>
        {plan.sights.map((sight, i) => {
          const leg = plan.legs[i];
          return (
            <li key={sight.id} className="relative pb-5 pl-11 last:pb-0">
              {leg && <span aria-hidden className="absolute top-7 bottom-0 left-[13px] border-l-2 border-dotted" style={{ borderColor: color }} />}
              <span aria-hidden className="absolute top-0 left-0 grid size-7 place-items-center rounded-full text-sm font-bold text-white" style={{ background: color, printColorAdjust: "exact" }}>{i + 1}</span>
              <PlaceLink place={sight} />
              <p className="text-sm text-soft">{capitalize(sight.description ?? sight.kind)}</p>
              {sight.address && <p className="text-sm text-soft">{sight.address}</p>}
              {leg && (
                <p className="mt-3 text-sm">
                  {leg.mode}, about {leg.minutes} min ({formatDistance(leg.distance_m)})
                  {leg.cost_usd > 0 && `, roughly $${Math.round(leg.cost_usd)}`}
                </p>
              )}
            </li>
          );
        })}
      </ol>

      {plan.restaurants.length > 0 && (
        <div className="mt-6 rounded-md bg-white p-4">
          <h4 className="mb-2 font-semibold">Eat nearby</h4>
          <ul className="grid gap-3 sm:grid-cols-3">
            {plan.restaurants.map((r) => (
              <li key={r.id} className="min-w-0 break-words">
                <PlaceLink place={r} />
                <p className="text-sm text-soft">{capitalize(r.kind)}, {formatDistance(r.distance_m ?? 0)} from a sight</p>
              </li>
            ))}
          </ul>
        </div>
      )}
    </article>
  );
}

function Stop({ stop }: { stop: StopPlan }) {
  return (
    <section className="mb-10">
      <h2 className="text-4xl font-extrabold">{stop.city.name}</h2>
      <p className="mt-1 mb-5 text-soft">
        {stop.suggested_mode} from {stop.arrive_from}, {stop.distance_km.toLocaleString()} km in a straight line
      </p>
      {stop.stays.length > 0 && (
        <div className="mb-6">
          <h3 className="mb-1 font-semibold">Where to stay</h3>
          <ul className="space-y-1">
            {stop.stays.map((s) => (
              <li key={s.id}>
                <PlaceLink place={s} />{" "}
                <span className="text-sm text-soft">{capitalize(s.kind)}, {formatDistance(s.distance_m ?? 0)} from the middle of your sights</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {stop.days.map((d) => <Day key={d.day} plan={d} />)}
    </section>
  );
}

export default function TripView({ trip, onEdit }: { trip: Itinerary; onEdit: () => void }) {
  const { request: req } = trip;
  const [selected, setSelected] = useState<number | null>(null);
  const [copied, setCopied] = useState<"Link copied" | "Copy it from the address bar" | null>(null);
  const days = useMemo(() => trip.stops.flatMap((s) => s.days), [trip]);
  const shown = useMemo(() => (selected ? days.filter((d) => d.day === selected) : days), [days, selected]);
  const short: Intl.DateTimeFormatOptions = { month: "short", day: "numeric" };

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(location.href);
      setCopied("Link copied");
    } catch {
      setCopied("Copy it from the address bar");
    }
  }

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-8">
      <header className="mb-8">
        <h1 className="text-4xl font-extrabold sm:text-6xl">
          {trip.stops.map((s) => s.city.name).join(", then ")}
        </h1>
        <p className="mt-3 text-lg">
          {formatDate(req.start_date, short)} to {formatDate(req.end_date, { ...short, year: "numeric" })}.{" "}
          {tripDays(req.start_date, req.end_date)} days, {req.travelers} {req.travelers === 1 ? "traveler" : "travelers"}, {req.budget} budget.
          Getting around between sights: roughly ${Math.round(trip.local_transport_usd)} for the group.
        </p>
        {trip.overview && <p className="mt-4 max-w-prose text-lg">{trip.overview}</p>}
        <div className="mt-5 flex flex-wrap gap-3 print:hidden">
          <button onClick={() => window.print()} className="min-h-11 rounded-md bg-ink px-5 font-semibold text-white">Print or save PDF</button>
          <button onClick={onEdit} className="min-h-11 rounded-md border border-ink px-5 font-semibold">Change trip</button>
          {trip.id && (
            <button onClick={copyLink} aria-live="polite" className="min-h-11 rounded-md border border-ink px-5 font-semibold">{copied ?? "Copy link"}</button>
          )}
        </div>
        {trip.ai_status === "failed" && (
          <p className="mt-4 text-sm text-soft print:hidden">The written notes couldn't be generated this time. The rest of the plan is complete.</p>
        )}
        {trip.warnings.length > 0 && (
          <ul className="mt-4 max-w-prose space-y-1 rounded-md bg-[#fdf1d8] p-3 text-[#6b4700]">
            {trip.warnings.map((w) => <li key={w}>{w}</li>)}
          </ul>
        )}
      </header>

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="print:hidden lg:order-2">
          <div className="lg:sticky lg:top-6">
            <div className="mb-3 flex flex-wrap gap-2" role="group" aria-label="Show on map">
              {[null, ...days.map((d) => d.day)].map((d) => (
                <button key={d ?? "all"} aria-pressed={selected === d} onClick={() => setSelected(d)}
                  className="min-h-9 min-w-9 rounded-full border border-line bg-white px-3 text-sm font-semibold aria-pressed:border-ink aria-pressed:bg-ink aria-pressed:text-white">
                  {d ? `Day ${d}` : "All days"}
                </button>
              ))}
            </div>
            <div className="h-80 lg:h-[calc(100vh-9rem)]"><TripMap days={shown} /></div>
          </div>
        </div>
        <div className="min-w-0">
          {trip.stops.map((s, i) => <Stop key={i} stop={s} />)}
          {trip.tips.length > 0 && (
            <section>
              <h2 className="mb-3 text-2xl font-bold">Before you go</h2>
              <ul className="max-w-prose list-disc space-y-2 pl-5">{trip.tips.map((t) => <li key={t}>{t}</li>)}</ul>
            </section>
          )}
        </div>
      </div>

      <footer className="mt-10 border-t border-line pt-5 text-sm text-soft">
        Check opening times before you go: some places may be closed. Travel times and costs are estimates.
        Places from OpenStreetMap and Wikidata, weather from Open-Meteo.
      </footer>
    </div>
  );
}
