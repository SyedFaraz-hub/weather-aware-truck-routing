import { useEffect, useMemo, useRef } from "react";
import { CircleMarker, MapContainer, Polyline, Popup, TileLayer, Tooltip, useMap } from "react-leaflet";
import { WeatherHeatLayer } from "./WeatherHeatLayer";
import { formatTime, levelColor, levelLabel } from "./risk";

function FitToPlan({ plan }) {
  const map = useMap();
  useEffect(() => {
    if (!plan) return;
    const pts = plan.routes.flatMap((r) => r.geometry);
    if (pts.length) map.fitBounds(pts, { padding: [40, 40] });
  }, [plan, map]);
  return null;
}

function FocusCheckpoint({ checkpoint }) {
  const map = useMap();
  useEffect(() => {
    if (checkpoint) map.flyTo([checkpoint.lat, checkpoint.lon], Math.max(map.getZoom(), 8), { duration: 0.6 });
  }, [checkpoint, map]);
  return null;
}

function HeatLayer({ points, hour, visible, intervalMiles }) {
  const map = useMap();
  const layerRef = useRef(null);
  useEffect(() => {
    const layer = new WeatherHeatLayer();
    layer.addTo(map);
    layerRef.current = layer;
    return () => {
      map.removeLayer(layer);
      layerRef.current = null;
    };
  }, [map]);
  useEffect(() => {
    layerRef.current?.setData(visible ? points : [], hour, intervalMiles * 0.9);
  }, [points, hour, visible, intervalMiles]);
  return null;
}

function CheckpointPopup({ cp }) {
  return (
    <div className="popup">
      <strong>
        Mile {cp.mile} · {levelLabel(cp.level)}
      </strong>
      <div>ETA {formatTime(cp.eta)}</div>
      <div>
        Wind {cp.wind_mph} mph (gusts {cp.gust_mph}) · Rain {cp.rain_in_hr} in/hr · Snow {cp.snow_in_hr} in/hr · {cp.temp_f}°F
      </div>
      {cp.drivers.length > 0 && <div>Driven by: {cp.drivers.join(", ")}</div>}
      {cp.load_rule && <div className="popup-rule">{cp.load_rule}</div>}
    </div>
  );
}

export default function MapView({ plan, selectedId, onSelect, hour, showHeat, heatPoints, focus }) {
  const selected = plan?.routes.find((r) => r.id === selectedId);
  const others = useMemo(() => plan?.routes.filter((r) => r.id !== selectedId) ?? [], [plan, selectedId]);

  return (
    <MapContainer center={[39.5, -98.35]} zoom={4} className="map" preferCanvas>
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>'
        url="https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png"
        subdomains="abcd"
        maxZoom={19}
      />
      {plan && (
        <>
          <FitToPlan plan={plan} />
          <FocusCheckpoint checkpoint={focus} />
          <HeatLayer points={heatPoints} hour={hour} visible={showHeat} intervalMiles={plan.request.interval_mi} />

          {others.map((r) => (
            <Polyline
              key={r.id}
              positions={r.geometry}
              pathOptions={{ color: "#5b6b82", weight: 5, opacity: 0.7, dashArray: "8 8" }}
              eventHandlers={{ click: () => onSelect(r.id) }}
            >
              <Tooltip sticky>{r.id}: click to select</Tooltip>
            </Polyline>
          ))}

          {selected && (
            <>
              <Polyline positions={selected.geometry} pathOptions={{ color: "#ffffff", weight: 11, opacity: 0.95 }} />
              {selected.risk_segments.map((seg, i) => (
                <Polyline key={i} positions={seg.coords} pathOptions={{ color: levelColor(seg.level), weight: 6, opacity: 1 }} />
              ))}
              {selected.checkpoints.map((cp) => (
                <CircleMarker
                  key={cp.index}
                  center={[cp.lat, cp.lon]}
                  radius={focus?.index === cp.index ? 10 : 6}
                  pathOptions={{ color: "#ffffff", weight: 2, fillColor: levelColor(cp.level), fillOpacity: 1 }}
                >
                  <Popup>
                    <CheckpointPopup cp={cp} />
                  </Popup>
                </CircleMarker>
              ))}
            </>
          )}

          <CircleMarker center={[plan.origin.lat, plan.origin.lon]} radius={9} pathOptions={{ color: "#fff", weight: 3, fillColor: "#1d4ed8", fillOpacity: 1 }}>
            <Tooltip permanent direction="top" offset={[0, -8]}>
              Start
            </Tooltip>
          </CircleMarker>
          <CircleMarker center={[plan.destination.lat, plan.destination.lon]} radius={9} pathOptions={{ color: "#fff", weight: 3, fillColor: "#111827", fillOpacity: 1 }}>
            <Tooltip permanent direction="top" offset={[0, -8]}>
              End
            </Tooltip>
          </CircleMarker>
        </>
      )}
    </MapContainer>
  );
}
