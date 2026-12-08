import L from "leaflet";
import { Fragment, useEffect } from "react";
import { MapContainer, Marker, Polyline, Popup, TileLayer, useMap, useMapEvents } from "react-leaflet";
import { hhmm, type Plan, type PlanRequest } from "../api";
import { driverColor } from "../lib/colors";

interface Props {
  request: PlanRequest;
  plan: Plan | undefined;
  nowIso: string;
  moved: Set<string>;
  onAdd: (lat: number, lng: number) => void;
}

const pharmacyIcon = L.divIcon({
  className: "",
  html: '<div class="stop" style="background:#111827;border-radius:4px">Rx</div>',
  iconSize: [22, 22],
});

function stopIcon(label: string, color: string, classes: string) {
  return L.divIcon({
    className: "",
    html: `<div class="stop ${classes}" style="background:${color}">${label}</div>`,
    iconSize: [22, 22],
  });
}

// Frames the scenario when a new one loads. Replan keeps the same pharmacy object, so no refit.
function FitToScenario({ request }: { request: PlanRequest }) {
  const map = useMap();
  useEffect(() => {
    const points = request.orders.map((o) => [o.lat, o.lng] as [number, number]);
    map.fitBounds(L.latLngBounds([[request.pharmacy.lat, request.pharmacy.lng], ...points]), { padding: [30, 30] });
  }, [request.pharmacy, map]); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}

function ClickToAdd({ onAdd }: { onAdd: Props["onAdd"] }) {
  useMapEvents({ click: (e) => onAdd(e.latlng.lat, e.latlng.lng) });
  return null;
}

export default function MapView({ request, plan, nowIso, moved, onAdd }: Props) {
  const driverIds = request.drivers.map((d) => d.id);
  const orders = new Map(request.orders.map((o) => [o.id, o]));
  const unassigned = plan?.unassigned ?? [];

  return (
    <MapContainer center={[request.pharmacy.lat, request.pharmacy.lng]} zoom={11} className="h-full w-full">
      {/* OSM's standard tiles, greyed in index.css so colored routes stand out. CARTO's light
          tiles now need an API key. */}
      <TileLayer
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
      />
      <FitToScenario request={request} />
      <ClickToAdd onAdd={onAdd} />
      <Marker position={[request.pharmacy.lat, request.pharmacy.lng]} icon={pharmacyIcon}>
        <Popup>Pharmacy: every run starts and ends here.</Popup>
      </Marker>

      {plan?.runs.map((run) => {
        const color = driverColor(driverIds, run.driver_id);
        const frozen = run.departure <= nowIso; // same date and offset, so strings compare
        return (
          <Fragment key={`${run.driver_id}-${run.run_no}`}>
            {run.geometry && (
              <Polyline
                positions={run.geometry.coordinates.map(([lng, lat]) => [lat, lng] as [number, number])}
                pathOptions={{ color, weight: 3, opacity: frozen ? 0.4 : 0.85, dashArray: frozen ? "6 6" : undefined }}
              />
            )}
            {run.stops.map((s, k) => {
              const o = orders.get(s.order_id)!;
              const classes = [s.late_min > 0 && "late", o.refrigerated && "fridge", frozen && "frozen",
                moved.has(s.order_id) && "moved"].filter(Boolean).join(" ");
              return (
                <Marker key={s.order_id} position={[o.lat, o.lng]} icon={stopIcon(String(k + 1), color, classes)}>
                  <Popup>
                    <b>{s.order_id}</b> · {run.driver_id} run {run.run_no}, stop {k + 1}
                    {o.refrigerated && " · refrigerated"}
                    <br />ETA {hhmm(s.eta)}, delivered {hhmm(s.delivered_at)}
                    {o.promised_by && <>, promised by {hhmm(o.promised_by)}</>}
                    <br />{s.late_min > 0 ? <span className="text-red-600">{s.late_min} min late</span> : "On time"}
                    {frozen && " · on the road (frozen)"}
                  </Popup>
                </Marker>
              );
            })}
          </Fragment>
        );
      })}

      {unassigned.map((u) => {
        const o = orders.get(u.order_id)!;
        return (
          <Marker key={u.order_id} position={[o.lat, o.lng]} icon={stopIcon("!", "#6b7280", "")}>
            <Popup><b>{u.order_id}</b> not assigned: {u.reason}</Popup>
          </Marker>
        );
      })}
    </MapContainer>
  );
}
