// Dates arrive as YYYY-MM-DD. Reading them as local time avoids off-by-one days.
export const parseDate = (iso: string) => new Date(`${iso}T00:00:00`);

export const formatDate = (iso: string, options: Intl.DateTimeFormatOptions) =>
  parseDate(iso).toLocaleDateString(undefined, options);

export function isoInDays(days: number, from = new Date()) {
  const d = new Date(from);
  d.setDate(d.getDate() + days);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export const tripDays = (start: string, end: string) =>
  Math.round((parseDate(end).getTime() - parseDate(start).getTime()) / 86_400_000) + 1;

export const formatDistance = (m: number) => (m < 950 ? `${Math.round(m / 10) * 10} m` : `${(m / 1000).toFixed(1)} km`);

export const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

// All dark enough for white numerals; repeated after a week.
const DAY_COLORS = ["#c93a26", "#1f5fae", "#24764a", "#8a3f94", "#a35a00", "#0b7480", "#9c2f5f"];
export const dayColor = (day: number) => DAY_COLORS[(day - 1) % DAY_COLORS.length];
