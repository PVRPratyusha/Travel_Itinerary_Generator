import { useEffect, useId, useState } from "react";
import { searchCities } from "./api";
import type { City } from "./types";

const describe = (c: City) => [c.name, c.region, c.country].filter(Boolean).join(", ");

interface Props {
  label: string;
  value: City | null;
  onChange: (city: City | null) => void;
  placeholder?: string;
}

/** Searchable city field. Only a city picked from the list counts, so every stop has real coordinates. */
export default function CityInput({ label, value, onChange, placeholder }: Props) {
  const id = useId();
  const [text, setText] = useState(value ? describe(value) : "");
  const [options, setOptions] = useState<City[]>([]);
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);

  useEffect(() => {
    const query = text.trim();
    if (value || query.length < 2) {
      setOptions([]);
      setStatus("");
      return;
    }
    const abort = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const found = await searchCities(query, abort.signal);
        setOptions(found);
        setActive(0);
        setStatus(found.length ? "" : `No city called “${query}”. Check the spelling.`);
      } catch (e) {
        if (!abort.signal.aborted) {
          setOptions([]);
          setStatus((e as Error).message);
        }
      }
    }, 250);
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [text, value]);

  function pick(city: City) {
    onChange(city);
    setText(describe(city));
    setOpen(false);
  }

  const showList = open && options.length > 0;

  return (
    <div className="relative">
      <label htmlFor={id} className="mb-1 block text-sm font-semibold">{label}</label>
      <input
        id={id}
        className="field"
        role="combobox"
        aria-expanded={showList}
        aria-controls={`${id}-list`}
        aria-activedescendant={showList ? `${id}-${active}` : undefined}
        aria-autocomplete="list"
        aria-describedby={`${id}-status`}
        autoComplete="off"
        placeholder={placeholder}
        value={text}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onChange={(e) => {
          setText(e.target.value);
          setOpen(true);
          if (value) onChange(null);
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape") setOpen(false);
          if (!showList) return;
          if (e.key === "ArrowDown") setActive((active + 1) % options.length);
          else if (e.key === "ArrowUp") setActive((active - 1 + options.length) % options.length);
          else if (e.key === "Enter") pick(options[active]);
          else return;
          e.preventDefault();
        }}
      />
      {showList && (
        <ul id={`${id}-list`} role="listbox" aria-label={label}
          className="absolute z-20 mt-1 max-h-72 w-full overflow-auto rounded-md border border-line bg-white py-1 shadow-lg">
          {options.map((city, i) => (
            <li key={`${city.lat},${city.lon}`} id={`${id}-${i}`} role="option" aria-selected={i === active}
              className={`cursor-pointer px-3 py-2 ${i === active ? "bg-paper" : ""}`}
              onMouseEnter={() => setActive(i)}
              // Runs before the input's blur, which would close the list.
              onMouseDown={(e) => { e.preventDefault(); pick(city); }}>
              <span className="font-semibold">{city.name}</span>{" "}
              <span className="text-sm text-soft">{[city.region, city.country].filter(Boolean).join(", ")}</span>
            </li>
          ))}
        </ul>
      )}
      <p id={`${id}-status`} role="status" className={status && open ? "mt-1 text-sm text-route" : "sr-only"}>{status}</p>
    </div>
  );
}
