import { useState } from "react";

const PRESETS = [
  { name: "Denver → Salt Lake City", origin: "Denver, CO", destination: "Salt Lake City, UT", load: 42000 },
  { name: "Chicago → Dallas", origin: "Chicago, IL", destination: "Dallas, TX", load: 36000 },
  { name: "Minneapolis → Billings", origin: "Minneapolis, MN", destination: "Billings, MT", load: 28000 },
];

function defaultDeparture() {
  const d = new Date(Date.now() + 24 * 3600 * 1000);
  d.setHours(8, 0, 0, 0);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export default function PlanForm({ loading, onSubmit }) {
  const [origin, setOrigin] = useState("Denver, CO");
  const [destination, setDestination] = useState("Salt Lake City, UT");
  const [departure, setDeparture] = useState(defaultDeparture);
  const [load, setLoad] = useState(42000);
  const [interval, setInterval] = useState(25);

  const submit = (e) => {
    e.preventDefault();
    onSubmit({
      origin,
      destination,
      departure: new Date(departure).toISOString(),
      load_lb: Number(load),
      interval_mi: Number(interval),
    });
  };

  return (
    <form className="card form" onSubmit={submit}>
      <div className="presets" role="group" aria-label="Example trips">
        {PRESETS.map((p) => (
          <button
            type="button"
            key={p.name}
            className="chip"
            onClick={() => {
              setOrigin(p.origin);
              setDestination(p.destination);
              setLoad(p.load);
            }}
          >
            {p.name}
          </button>
        ))}
      </div>
      <label>
        Origin
        <input value={origin} onChange={(e) => setOrigin(e.target.value)} placeholder="City, address or lat,lon" required />
      </label>
      <label>
        Destination
        <input value={destination} onChange={(e) => setDestination(e.target.value)} placeholder="City, address or lat,lon" required />
      </label>
      <div className="row">
        <label>
          Departure (your local time)
          <input type="datetime-local" value={departure} onChange={(e) => setDeparture(e.target.value)} required />
        </label>
        <label>
          Load weight (lb)
          <input type="number" min="0" max="80000" step="500" value={load} onChange={(e) => setLoad(e.target.value)} required />
        </label>
      </div>
      <label>
        Weather checkpoint spacing
        <select value={interval} onChange={(e) => setInterval(e.target.value)}>
          <option value="10">Every 10 miles</option>
          <option value="25">Every 25 miles</option>
          <option value="50">Every 50 miles</option>
        </select>
      </label>
      <button className="primary" type="submit" disabled={loading}>
        {loading ? "Finding the safest route…" : "Find safest route"}
      </button>
    </form>
  );
}
