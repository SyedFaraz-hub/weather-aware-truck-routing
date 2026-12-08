import { LEVELS, addHours, formatTime, levelColor, levelLabel, worstLevelAtHour } from "./risk";

export default function HeatSlider({ plan, hour, onHour, show, onShow, heatPoints }) {
  const worst = worstLevelAtHour(heatPoints, hour);
  const when = addHours(plan.request.departure, hour);
  return (
    <div className="heatbar">
      <div className="heat-top">
        <label className="toggle">
          <input type="checkbox" checked={show} onChange={(e) => onShow(e.target.checked)} /> Weather heatmap
        </label>
        <span className="heat-time">
          +{hour} h · {formatTime(when)}
        </span>
        <span className="pill" style={{ background: levelColor(worst) }} title="Worst weather anywhere along the corridor at this hour">
          Corridor worst: {levelLabel(worst)}
        </span>
      </div>
      <input
        type="range"
        min="0"
        max={plan.meta.heatmap_hours}
        step="1"
        value={hour}
        onChange={(e) => onHour(Number(e.target.value))}
        aria-label="Forecast hours after departure"
        disabled={!show}
      />
      <div className="legend">
        {LEVELS.map((l) => (
          <span key={l.key}>
            <i style={{ background: l.color }} />
            {l.label}
          </span>
        ))}
      </div>
    </div>
  );
}
