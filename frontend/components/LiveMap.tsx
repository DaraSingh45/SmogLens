"use client";
import { CircleMarker, MapContainer, Popup, TileLayer, useMap } from "react-leaflet";
import { useEffect } from "react";
import { media, Reading } from "@/lib/api";

function Fit({ pts }: { pts: { lat: number; lon: number }[] }) {
  const map = useMap();
  useEffect(() => {
    if (pts.length) map.fitBounds(pts.map((p) => [p.lat, p.lon]) as any, { padding: [60, 60], maxZoom: 13 });
  }, [pts, map]);
  return null;
}

export default function LiveMap({ readings: all }: { readings: Reading[] }) {
  const readings = all.filter((r) => r.lat != null && r.lon != null) as (Reading & { lat: number; lon: number })[];
  return (
    <MapContainer center={[28.61, 77.21]} zoom={10} className="h-full w-full rounded-3xl" zoomControl={false}>
      <TileLayer url="https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png"
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/">CARTO</a>' />
      <Fit pts={readings} />
      {readings.map((r) => (
        <div key={r.id}>
          <CircleMarker center={[r.lat, r.lon]} radius={22} pathOptions={{ color: r.color, weight: 0, fillOpacity: 0.35, className: "pulse-marker" }} interactive={false} />
          <CircleMarker center={[r.lat, r.lon]} radius={9} pathOptions={{ color: "#fff", weight: 1.5, fillColor: r.color, fillOpacity: 0.95 }}>
            <Popup>
              <div className="w-48">
                {r.thumb && /* eslint-disable-next-line @next/next/no-img-element */ <img src={media(r.thumb)} alt="" className="mb-2 h-24 w-full rounded-lg object-cover" />}
                <p className="text-xs opacity-60">{r.place || `${r.lat.toFixed(3)}, ${r.lon.toFixed(3)}`}</p>
                <p className="mt-1 text-lg font-bold" style={{ color: r.color }}>{Math.round(r.pm25)} µg/m³ · {r.category}</p>
                <p className="text-xs opacity-60">{new Date(r.ts * 1000).toLocaleString()} {r.historical ? "· historical" : ""} {r.fog ? "· fog" : ""}</p>
              </div>
            </Popup>
          </CircleMarker>
        </div>
      ))}
    </MapContainer>
  );
}
