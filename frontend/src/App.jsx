import { useMemo, useRef, useState } from "react";
import { planTrip } from "./api";
import CheckpointTable from "./CheckpointTable";
import HeatSlider from "./HeatSlider";
import MapView from "./MapView";
import PlanForm from "./PlanForm";
import RouteList from "./RouteList";
import { mergeHeatPoints } from "./risk";

export default function App() {
  const [plan, setPlan] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [hour, setHour] = useState(0);
  const [showHeat, setShowHeat] = useState(true);
  const [focus, setFocus] = useState(null);
  const abortRef = useRef(null);

  const heatPoints = useMemo(() => (plan ? mergeHeatPoints(plan.routes) : []), [plan]);
  const selected = plan?.routes.find((r) => r.id === selectedId);

  async function submit(payload) {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setError("");
    try {
      const result = await planTrip(payload, controller.signal);
      setPlan(result);
      setSelectedId(result.recommendation.route_id);
      setHour(0);
      setFocus(null);
    } catch (e) {
      if (e.name !== "AbortError") setError(e.message);
    } finally {
      if (abortRef.current === controller) setLoading(false);
    }
  }

  return (
    <div className="app">
      <aside className="sidebar">
        <header>
          <h1>Weather-Aware Truck Routing</h1>
          <p>Compare three routes by weather risk, load weight and travel time.</p>
        </header>
        <PlanForm loading={loading} onSubmit={submit} />
        {loading && (
          <div className="status" role="status">
            <span className="spinner" /> Fetching routes and weather along each corridor…
          </div>
        )}
        {error && (
          <div className="status error" role="alert">
            {error}
          </div>
        )}
        {plan && (
          <>
            <RouteList plan={plan} selectedId={selectedId} onSelect={(id) => { setSelectedId(id); setFocus(null); }} />
            {selected && <CheckpointTable route={selected} onFocus={setFocus} focusIndex={focus?.index} />}
            <footer>
              Routes: OSRM · Weather: Open-Meteo · Map: OpenStreetMap/CARTO. Travel times are scaled ×{plan.meta.speed_factor} for a loaded truck. Times shown in your local time zone.
            </footer>
          </>
        )}
      </aside>
      <main className="mapwrap">
        <MapView plan={plan} selectedId={selectedId} onSelect={setSelectedId} hour={hour} showHeat={showHeat} heatPoints={heatPoints} focus={focus} />
        {plan && <HeatSlider plan={plan} hour={hour} onHour={setHour} show={showHeat} onShow={setShowHeat} heatPoints={heatPoints} />}
        {!plan && !loading && <div className="empty">Enter a trip and press “Find safest route” to see routes, checkpoints and the weather heatmap.</div>}
      </main>
    </div>
  );
}
