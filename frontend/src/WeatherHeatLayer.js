import L from "leaflet";
import { levelColor } from "./risk";

// Alpha at the centre of each blob, by risk level. Low risk is kept faint so the
// eye is drawn to the dangerous stretches.
const CENTER_ALPHA = [0.3, 0.52, 0.62, 0.72, 0.78];

function hexToRgb(hex) {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
const COLORS = [0, 1, 2, 3, 4].map((l) => hexToRgb(levelColor(l)));

/**
 * Canvas "weather heatmap": a soft, risk-coloured blob at each corridor point.
 * Points are painted lowest risk first, so worse weather is never hidden underneath.
 * Changing the forecast hour only repaints one canvas, which keeps the slider smooth.
 */
export const WeatherHeatLayer = L.Layer.extend({
  initialize() {
    this._points = [];
    this._hour = 0;
    this._radiusMiles = 20;
    this._raf = null;
  },

  onAdd(map) {
    this._map = map;
    const pane = map.getPane("weatherHeat") || map.createPane("weatherHeat");
    pane.style.zIndex = 350;
    pane.style.pointerEvents = "none";
    this._canvas = L.DomUtil.create("canvas", "weather-heat leaflet-zoom-hide");
    pane.appendChild(this._canvas);
    map.on("moveend zoomend resize", this._reset, this);
    this._reset();
  },

  onRemove(map) {
    map.off("moveend zoomend resize", this._reset, this);
    if (this._raf) cancelAnimationFrame(this._raf);
    L.DomUtil.remove(this._canvas);
  },

  setData(points, hour, radiusMiles) {
    this._points = points;
    this._hour = hour;
    this._radiusMiles = radiusMiles;
    this._schedule();
  },

  _reset() {
    if (!this._map) return;
    const size = this._map.getSize();
    const dpr = window.devicePixelRatio || 1;
    const topLeft = this._map.containerPointToLayerPoint([0, 0]);
    L.DomUtil.setPosition(this._canvas, topLeft);
    this._canvas.width = size.x * dpr;
    this._canvas.height = size.y * dpr;
    this._canvas.style.width = `${size.x}px`;
    this._canvas.style.height = `${size.y}px`;
    this._dpr = dpr;
    this._schedule();
  },

  _schedule() {
    if (this._raf || !this._map) return;
    this._raf = requestAnimationFrame(() => {
      this._raf = null;
      this._draw();
    });
  },

  _pixelRadius(lat) {
    const zoom = this._map.getZoom();
    const milesPerPixel = (69.17 * Math.cos((lat * Math.PI) / 180) * 360) / (256 * 2 ** zoom);
    return Math.max(10, Math.min(90, this._radiusMiles / milesPerPixel));
  },

  _draw() {
    if (!this._map || !this._canvas) return;
    const ctx = this._canvas.getContext("2d");
    const { x: w, y: h } = this._map.getSize();
    ctx.setTransform(this._dpr, 0, 0, this._dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const bounds = this._map.getBounds().pad(0.3);
    const visible = [];
    for (const p of this._points) {
      if (!bounds.contains([p.lat, p.lon])) continue;
      visible.push({ p, level: p.levels[this._hour] ?? 0 });
    }
    visible.sort((a, b) => a.level - b.level);
    for (const { p, level } of visible) {
      const pt = this._map.latLngToContainerPoint([p.lat, p.lon]);
      const r = this._pixelRadius(p.lat);
      const [cr, cg, cb] = COLORS[level];
      const g = ctx.createRadialGradient(pt.x, pt.y, 0, pt.x, pt.y, r);
      g.addColorStop(0, `rgba(${cr},${cg},${cb},${CENTER_ALPHA[level]})`);
      g.addColorStop(0.55, `rgba(${cr},${cg},${cb},${CENTER_ALPHA[level] * 0.55})`);
      g.addColorStop(1, `rgba(${cr},${cg},${cb},0)`);
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, r, 0, Math.PI * 2);
      ctx.fill();
    }
  },
});
