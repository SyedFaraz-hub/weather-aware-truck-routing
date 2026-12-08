// Shared presentation helpers for risk levels (the backend owns the actual risk logic).
export const LEVELS = [
  { key: "low", label: "Low", color: "#2f9e5b" },
  { key: "moderate", label: "Moderate", color: "#d9a400" },
  { key: "high", label: "High", color: "#ee8222" },
  { key: "severe", label: "Severe", color: "#d3342b" },
  { key: "no_travel", label: "No Travel", color: "#6a1b9a" },
];

export const levelColor = (level) => LEVELS[Math.max(0, Math.min(4, level))].color;
export const levelLabel = (level) => LEVELS[Math.max(0, Math.min(4, level))].label;

export function formatDuration(minutes) {
  const h = Math.floor(minutes / 60);
  const m = Math.round(minutes % 60);
  return h ? `${h}h ${String(m).padStart(2, "0")}m` : `${m}m`;
}

export function formatTime(iso, withDate = true) {
  const d = new Date(iso);
  return new Intl.DateTimeFormat(undefined, {
    weekday: withDate ? "short" : undefined,
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  }).format(d);
}

export function formatClock(iso) {
  return new Intl.DateTimeFormat(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" }).format(new Date(iso));
}

export function addHours(iso, hours) {
  return new Date(new Date(iso).getTime() + hours * 3600 * 1000).toISOString();
}

// Merge the corridor points of every route so the heatmap covers all route options.
// Points closer than ~0.03 degrees are merged, keeping the worst level for each hour.
export function mergeHeatPoints(routes) {
  const merged = new Map();
  for (const route of routes) {
    for (const p of route.heatmap) {
      const key = `${Math.round(p.lat / 0.03)}:${Math.round(p.lon / 0.03)}`;
      const existing = merged.get(key);
      if (!existing) merged.set(key, { lat: p.lat, lon: p.lon, levels: [...p.levels] });
      else p.levels.forEach((lvl, i) => (existing.levels[i] = Math.max(existing.levels[i], lvl)));
    }
  }
  return [...merged.values()];
}

export function worstLevelAtHour(points, hour) {
  let worst = 0;
  for (const p of points) worst = Math.max(worst, p.levels[hour] ?? 0);
  return worst;
}
