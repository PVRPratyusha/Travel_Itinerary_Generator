import L from "leaflet";
import { useEffect } from "react";
import { MapContainer, Marker, Polyline, Popup, TileLayer, useMap } from "react-leaflet";
import { dayColor } from "./format";
import type { DayPlan } from "./types";

const pin = (day: number, order: number) =>
  L.divIcon({
    className: "",
    html: `<span class="pin" style="width:26px;height:26px;background:${dayColor(day)}">${order}</span>`,
    iconSize: [26, 26],
    iconAnchor: [13, 13],
  });

function FitTo({ days }: { days: DayPlan[] }) {
  const map = useMap();
  useEffect(() => {
    const points = days.flatMap((d) => d.sights.map((s) => [s.lat, s.lon] as [number, number]));
    if (points.length) map.fitBounds(points, { padding: [36, 36], maxZoom: 15 });
  }, [map, days]);
  return null;
}

/** Sights at their real coordinates, numbered in visiting order and coloured by day. */
export default function TripMap({ days }: { days: DayPlan[] }) {
  return (
    <MapContainer center={[20, 0]} zoom={2} className="h-full w-full rounded-lg" scrollWheelZoom={false}>
      <TileLayer
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
      />
      {days.map((d) => (
        <Polyline key={d.day} positions={d.sights.map((s) => [s.lat, s.lon])}
          pathOptions={{ color: dayColor(d.day), weight: 3, dashArray: "2 7" }} />
      ))}
      {days.flatMap((d) => d.sights.map((s, i) => (
        <Marker key={`${d.day}-${s.id}`} position={[s.lat, s.lon]} icon={pin(d.day, i + 1)} title={s.name} alt={`Day ${d.day}, stop ${i + 1}: ${s.name}`}>
          <Popup><strong>{s.name}</strong><br />Day {d.day}, stop {i + 1}</Popup>
        </Marker>
      )))}
      <FitTo days={days} />
    </MapContainer>
  );
}
