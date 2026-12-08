import { LEVELS, formatDuration, formatTime, levelColor } from "./risk";

function RiskBar({ route }) {
  const m = route.summary.miles_by_level;
  const total = route.distance_mi || 1;
  return (
    <div className="riskbar" role="img" aria-label="Miles by risk level">
      {LEVELS.map((l) =>
        m[l.key] > 0 ? <span key={l.key} style={{ width: `${(m[l.key] / total) * 100}%`, background: l.color }} title={`${l.label}: ${m[l.key]} mi`} /> : null
      )}
    </div>
  );
}

export default function RouteList({ plan, selectedId, onSelect }) {
  const { recommendation } = plan;
  return (
    <section className="card" aria-label="Route options">
      <h2>Route options</h2>
      <div className="reco">
        <strong>Recommended: {recommendation.route_id}</strong>
        {recommendation.reasons.map((r) => (
          <div key={r}>{r}</div>
        ))}
        {recommendation.warnings.map((w) => (
          <div key={w} className="warn">
            ⚠ {w}
          </div>
        ))}
      </div>
      <ul className="routes">
        {plan.routes.map((r) => {
          const m = r.summary.miles_by_level;
          return (
            <li key={r.id}>
              <button className={`route ${r.id === selectedId ? "selected" : ""}`} onClick={() => onSelect(r.id)} aria-pressed={r.id === selectedId}>
                <div className="route-head">
                  <span className="route-name">
                    {r.id}
                    {r.recommended && <span className="badge">Recommended</span>}
                  </span>
                  <span className="rank">#{r.rank}</span>
                </div>
                <div className="via">via {r.via}</div>
                <div className="stats">
                  <span>{r.distance_mi} mi</span>
                  <span>{formatDuration(r.duration_min)}</span>
                  <span>Arrive {formatTime(r.arrival)}</span>
                </div>
                <RiskBar route={r} />
                <div className="miles">
                  <span style={{ color: levelColor(4) }}>No Travel {m.no_travel} mi</span>
                  <span style={{ color: levelColor(3) }}>Severe {m.severe} mi</span>
                  <span style={{ color: levelColor(2) }}>High {m.high} mi</span>
                  <span>Avg risk {r.summary.avg_risk.toFixed(2)}</span>
                </div>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
