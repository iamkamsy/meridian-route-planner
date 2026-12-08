import { hhmm, minutesOf, type Driver, type Plan } from "../api";
import { driverColor } from "../lib/colors";

interface Props {
  plan: Plan;
  drivers: Driver[];
  now: number; // minutes since midnight
  offline: Set<string>;
  canGoOffline: boolean;
  onOffline: (id: string) => void;
}

// One row per driver across the shift: a bar per run (leave to back), a tick per stop
// (red if late), and a line at "now". Runs left of the line have left and won't change.
export default function DriverTimeline({ plan, drivers, now, offline, canGoOffline, onOffline }: Props) {
  const ids = drivers.map((d) => d.id);
  const start = Math.min(...drivers.map((d) => minutesOf(d.shift_start)));
  const end = Math.max(...drivers.map((d) => minutesOf(d.shift_end)));
  const pct = (minutes: number) => `${(minutes / (end - start)) * 100}%`; // a length of time
  const x = (m: number) => pct(m - start); // a time of day
  const hours = Array.from({ length: Math.floor((end - start) / 120) + 1 }, (_, k) => start + k * 120);

  return (
    <div className="text-xs">
      {drivers.map((d) => {
        const runs = plan.runs.filter((r) => r.driver_id === d.id);
        const out = offline.has(d.id);
        return (
          <div key={d.id} className="flex items-center gap-2 py-0.5">
            <span className="w-8 shrink-0">{d.id}</span>
            <div className="relative h-4 flex-1 rounded-sm bg-gray-100">
              {runs.map((r) => {
                const leave = minutesOf(r.departure);
                return (
                  <div key={r.run_no} className="absolute inset-y-0 rounded-sm"
                    title={`Run ${r.run_no}: ${hhmm(r.departure)}–${hhmm(r.return_at)}, ${r.stops.length} stops`}
                    style={{
                      left: x(leave), width: pct(minutesOf(r.return_at) - leave),
                      background: driverColor(ids, d.id), opacity: leave <= now ? 0.45 : 1,
                    }}>
                    {r.stops.map((s) => (
                      <span key={s.order_id}
                        title={`${s.order_id} ${hhmm(s.delivered_at)}${s.late_min ? `, ${s.late_min} min late` : ""}`}
                        className={`absolute inset-y-0 w-0.5 ${s.late_min ? "bg-red-600" : "bg-white"}`}
                        style={{ left: `${((minutesOf(s.eta) - leave) / (minutesOf(r.return_at) - leave)) * 100}%` }} />
                    ))}
                  </div>
                );
              })}
              <div className="absolute -inset-y-0.5 w-px bg-gray-900" style={{ left: x(now) }} />
            </div>
            {out ? (
              <span className="w-14 shrink-0 text-gray-500">offline</span>
            ) : (
              <button className="w-14 shrink-0 rounded border px-1 disabled:opacity-40" disabled={!canGoOffline}
                title={`${d.id} finishes the run they're on and takes no more; their other orders are re-planned`}
                onClick={() => onOffline(d.id)}>
                offline
              </button>
            )}
          </div>
        );
      })}
      <div className="relative ml-10 mr-16 h-4 text-gray-500">
        {hours.map((m) => (
          <span key={m} className="absolute -translate-x-1/2" style={{ left: x(m) }}>{String(m / 60).padStart(2, "0")}:00</span>
        ))}
      </div>
      <p className="mt-1 text-gray-500">
        Bars are runs (leave to back), white ticks are deliveries, red ticks are late. Faded runs left before now.
      </p>
    </div>
  );
}
