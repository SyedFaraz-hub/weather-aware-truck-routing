import { formatClock, levelColor, levelLabel } from "./risk";

export default function CheckpointTable({ route, onFocus, focusIndex }) {
  return (
    <section className="card" aria-label="Checkpoints">
      <h2>
        {route.id} checkpoints <small>({route.checkpoints.length})</small>
      </h2>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Mile</th>
              <th>ETA (local)</th>
              <th>Wind (gust)</th>
              <th>Rain</th>
              <th>Snow</th>
              <th>Risk</th>
            </tr>
          </thead>
          <tbody>
            {route.checkpoints.map((cp) => (
              <tr key={cp.index} className={cp.index === focusIndex ? "focus" : ""} onClick={() => onFocus(cp)} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && onFocus(cp)}>
                <td>{cp.mile}</td>
                <td>{formatClock(cp.eta)}</td>
                <td>
                  {cp.wind_mph} ({cp.gust_mph})
                </td>
                <td>{cp.rain_in_hr}</td>
                <td>{cp.snow_in_hr}</td>
                <td>
                  <span className="pill" style={{ background: levelColor(cp.level) }} title={cp.load_rule || ""}>
                    {levelLabel(cp.level)}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="hint">Rain and snow are inches per hour; wind is mph. Click a row to zoom to that checkpoint.</p>
    </section>
  );
}
