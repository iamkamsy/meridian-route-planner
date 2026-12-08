import type { Metrics, Plan, Strategy } from "../api";

const STRATEGIES: Strategy[] = ["baseline", "greedy", "full"];

// [field, label, true when higher is better]
const ROWS: [keyof Metrics, string, boolean][] = [
  ["delivered", "Delivered", true],
  ["total_drive_min", "Total drive (min)", false],
  ["late_count", "Late deliveries", false],
  ["avg_delivery_min", "Avg delivery (min)", false],
  ["drive_per_delivery", "Drive / delivery (min)", false],
  ["unassigned_count", "Unassigned", false],
];

export default function MetricsCompare({ plans }: { plans: Partial<Record<Strategy, Plan>> }) {
  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="text-left text-gray-500">
          <th className="font-normal" />
          {STRATEGIES.map((s) => <th key={s} className="text-right font-medium">{s}</th>)}
        </tr>
      </thead>
      <tbody>
        {ROWS.map(([key, label, higherIsBetter]) => {
          const values = STRATEGIES.map((s) => plans[s]?.metrics[key]);
          const known = values.filter((v): v is number => v !== undefined);
          const best = higherIsBetter ? Math.max(...known) : Math.min(...known);
          return (
            <tr key={key} className="border-t border-gray-100">
              <td className="py-1 text-gray-600">{label}</td>
              {values.map((v, k) => (
                <td key={k} className={`text-right tabular-nums ${v === best ? "font-semibold text-emerald-700" : ""}`}>
                  {v ?? "…"}
                  {v === best && <span className="sr-only"> (best)</span>}
                </td>
              ))}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
