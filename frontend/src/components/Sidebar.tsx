import type { Strategy } from "../api";

export const SIZES = [10, 50, 200];
const STRATEGIES: Strategy[] = ["baseline", "greedy", "full"];

interface Props {
  size: number; setSize: (n: number) => void;
  seed: number; setSeed: (n: number) => void;
  strategy: Strategy; setStrategy: (s: Strategy) => void;
  now: number; setNow: (n: number) => void;
  fridge: boolean; setFridge: (b: boolean) => void;
  busy: boolean; canReplan: boolean;
  onPlan: () => void;
}

const clock = (m: number) => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;

export default function Sidebar(p: Props) {
  return (
    <div className="space-y-4">
      <div className="flex items-end gap-2">
        <label className="text-sm">
          Orders
          <select className="mt-1 block rounded border px-2 py-1" value={p.size} onChange={(e) => p.setSize(Number(e.target.value))}>
            {SIZES.map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
        <label className="text-sm">
          Seed
          <input type="number" min={0} className="mt-1 block w-20 rounded border px-2 py-1" value={p.seed}
            onChange={(e) => p.setSeed(Number(e.target.value))} />
        </label>
        <button className="rounded bg-gray-900 px-4 py-1.5 text-white disabled:opacity-50" disabled={p.busy} onClick={p.onPlan}>
          Plan
        </button>
      </div>

      <fieldset className="text-sm">
        <legend className="mb-1 text-gray-600">Show on map</legend>
        <div className="flex gap-1">
          {STRATEGIES.map((s) => (
            <button key={s} onClick={() => p.setStrategy(s)} aria-pressed={p.strategy === s}
              className={`rounded border px-3 py-1 ${p.strategy === s ? "border-gray-900 bg-gray-900 text-white" : ""}`}>
              {s}
            </button>
          ))}
        </div>
      </fieldset>

      <fieldset className="space-y-2 rounded border border-gray-200 p-3 text-sm">
        <legend className="px-1 text-gray-600">Replan</legend>
        <label className="block">
          Now: <b>{clock(p.now)}</b>
          <input type="range" min={480} max={960} step={5} value={p.now} className="block w-full"
            onChange={(e) => p.setNow(Number(e.target.value))} />
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={p.fridge} onChange={(e) => p.setFridge(e.target.checked)} />
          New order is refrigerated
        </label>
        <p className="text-gray-500">
          {p.canReplan ? "Click the map to add an order placed now. Runs that left by now stay as they are (dashed)."
            : "Plan a scenario first."}
        </p>
      </fieldset>
    </div>
  );
}
