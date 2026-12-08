import { useState } from "react";
import { atMinutes, getScenario, postPlan, postReplan, type Order, type Plan, type PlanRequest, type Strategy } from "./api";
import DriverTimeline from "./components/DriverTimeline";
import MapView from "./components/MapView";
import MetricsCompare from "./components/MetricsCompare";
import RunList from "./components/RunList";
import Sidebar from "./components/Sidebar";
import { movedOrders } from "./lib/diff";

export default function App() {
  const [size, setSize] = useState(50);
  const [seed, setSeed] = useState(0);
  const [strategy, setStrategy] = useState<Strategy>("full");
  const [now, setNow] = useState(480); // minutes since midnight, for the slider
  const [fridge, setFridge] = useState(false);

  const [request, setRequest] = useState<PlanRequest | null>(null);
  const [plans, setPlans] = useState<Partial<Record<Strategy, Plan>>>({});
  const [moved, setMoved] = useState<Set<string>>(new Set());
  const [offline, setOffline] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // The slider's time on the scenario's own date and offset.
  const nowIso = request ? atMinutes(request.drivers[0].shift_start, now) : "";

  async function run(label: string, work: () => Promise<void>) {
    setBusy(label);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(null);
    }
  }

  // Fetch a scenario, then plan it with all three strategies at once.
  const onPlan = () =>
    run("Planning with all three strategies…", async () => {
      const scenario = await getScenario(size, seed);
      setRequest(scenario);
      setPlans({});
      setMoved(new Set());
      setOffline(new Set());
      setNow(480);
      const strategies: Strategy[] = ["baseline", "greedy", "full"];
      await Promise.all(strategies.map(async (s) => {
        const plan = await postPlan(scenario, s);
        setPlans((p) => ({ ...p, [s]: plan }));
      }));
    });

  // Replan the full plan at now, on top of the last one, and highlight what moved.
  const replanWith = (label: string, next: PlanRequest, out: Set<string>) => {
    const previous = plans.full;
    if (!previous || busy) return;
    run(label, async () => {
      const plan = await postReplan(next, nowIso, previous, [...out]);
      setRequest(next);
      setOffline(out);
      setPlans((p) => ({ ...p, full: plan }));
      setMoved(movedOrders(previous, plan));
      setStrategy("full");
    });
  };

  // A click on the map: a new order placed now.
  const onAdd = (lat: number, lng: number) => {
    if (!request) return;
    const added = request.orders.filter((o) => o.id.startsWith("new")).length + 1;
    const order: Order = { id: `new${added}`, lat, lng, size: 1, refrigerated: fridge, placed_at: nowIso };
    replanWith("Replanning…", { ...request, orders: [...request.orders, order] }, offline);
  };

  // A driver stops now: they finish the run they're on, the rest of their orders move.
  const onOffline = (id: string) => {
    if (request) replanWith(`Replanning without ${id}…`, request, new Set([...offline, id]));
  };

  const shown = plans[strategy];
  const driverIds = request?.drivers.map((d) => d.id) ?? [];

  return (
    <div className="flex h-screen text-gray-900">
      <aside className="w-96 shrink-0 space-y-5 overflow-y-auto border-r border-gray-200 p-4">
        <header>
          <h1 className="text-lg font-semibold">Meridian Route Planner</h1>
          <p className="text-sm text-gray-500">One pharmacy's delivery day: who takes what, in what order.</p>
        </header>
        <Sidebar
          size={size} setSize={setSize} seed={seed} setSeed={setSeed}
          strategy={strategy} setStrategy={setStrategy} now={now} setNow={setNow}
          fridge={fridge} setFridge={setFridge} busy={busy !== null} canReplan={!!plans.full}
          onPlan={onPlan}
        />
        {busy && <p className="text-sm text-gray-600" role="status">{busy}</p>}
        {error && <p className="break-words text-sm text-red-700" role="alert">{error}</p>}
        {request && (
          <section>
            <h2 className="mb-1 text-sm font-medium text-gray-600">Metrics</h2>
            <MetricsCompare plans={plans} />
            {moved.size > 0 && (
              <p className="mt-1 text-xs text-gray-500">
                full includes the replans (orders added, drivers offline); baseline and greedy don't. {moved.size} orders moved
                in the last replan (pulsing).
              </p>
            )}
          </section>
        )}
        {request && shown && (
          <section>
            <h2 className="mb-1 text-sm font-medium text-gray-600">Driver day ({strategy})</h2>
            <DriverTimeline plan={shown} drivers={request.drivers} now={now} offline={offline}
              canGoOffline={strategy === "full" && !!plans.full && !busy && offline.size < request.drivers.length - 1}
              onOffline={onOffline} />
          </section>
        )}
        {request && shown && (
          <section>
            <h2 className="mb-1 text-sm font-medium text-gray-600">Runs ({strategy})</h2>
            <RunList plan={shown} driverIds={driverIds} nowIso={nowIso} />
          </section>
        )}
      </aside>
      <main className="flex-1">
        {request ? (
          <MapView request={request} plan={shown} nowIso={nowIso} moved={strategy === "full" ? moved : new Set()} onAdd={onAdd} />
        ) : (
          <div className="flex h-full items-center justify-center text-gray-500">Pick a scenario and press Plan.</div>
        )}
      </main>
    </div>
  );
}
