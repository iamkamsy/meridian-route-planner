import { hhmm, type Plan } from "../api";
import { driverColor } from "../lib/colors";

export default function RunList({ plan, driverIds, nowIso }: { plan: Plan; driverIds: string[]; nowIso: string }) {
  return (
    <div className="space-y-1 text-sm">
      {driverIds.map((id) => {
        const runs = plan.runs.filter((r) => r.driver_id === id);
        return (
          <details key={id} className="rounded border border-gray-200 px-2 py-1">
            <summary className="cursor-pointer">
              <span className="mr-2 inline-block h-3 w-3 rounded-full align-middle" style={{ background: driverColor(driverIds, id) }} />
              {id} · {runs.length} runs, {runs.reduce((n, r) => n + r.stops.length, 0)} stops
            </summary>
            {runs.map((run) => (
              <div key={run.run_no} className="mt-1 pl-5">
                <div className="text-gray-600">
                  Run {run.run_no}: {hhmm(run.departure)}–{hhmm(run.return_at)}
                  {run.departure <= nowIso && <span className="ml-1 text-xs text-gray-400">(on the road)</span>}
                </div>
                <ol className="list-decimal pl-5">
                  {run.stops.map((s) => (
                    <li key={s.order_id}>
                      {s.order_id} · {hhmm(s.eta)}
                      {s.late_min > 0 && <span className="ml-1 rounded bg-red-100 px-1 text-xs text-red-700">{s.late_min} min late</span>}
                    </li>
                  ))}
                </ol>
              </div>
            ))}
          </details>
        );
      })}
    </div>
  );
}
