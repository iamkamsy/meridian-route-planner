// Hand-written mirrors of the Pydantic models in meridian/models.py. Times are ISO-8601 strings.

export type Strategy = "baseline" | "greedy" | "full";

export interface Driver { id: string; shift_start: string; shift_end: string; capacity: number }
export interface Order {
  id: string; lat: number; lng: number; size: 1 | 2 | 3; refrigerated: boolean;
  placed_at: string; ready_at?: string | null; promised_by?: string | null;
}
export interface PlanRequest { pharmacy: { lat: number; lng: number }; drivers: Driver[]; orders: Order[] }

export interface Stop { order_id: string; eta: string; delivered_at: string; late_min: number }
export interface Run {
  driver_id: string; run_no: number; departure: string; return_at: string; stops: Stop[];
  geometry: { type: "LineString"; coordinates: [number, number][] } | null; // [lng, lat]
}
export interface Metrics {
  total_drive_min: number; late_count: number; avg_delivery_min: number;
  unassigned_count: number; delivered: number; drive_per_delivery: number;
}
export interface Plan { runs: Run[]; unassigned: { order_id: string; reason: string }[]; metrics: Metrics }

async function call<T>(url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, body === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`${res.status}: ${await res.text()}`);
  return res.json();
}

export const getScenario = (size: number, seed: number) =>
  call<PlanRequest>(`/api/scenario?size=${size}&seed=${seed}`);

export const postPlan = (request: PlanRequest, strategy: Strategy) =>
  call<Plan>(`/api/plan?strategy=${strategy}`, request);

export const postReplan = (request: PlanRequest, now: string, previous_plan: Plan, offline: string[]) =>
  call<Plan>("/api/replan", { ...request, now, previous_plan, offline });

// "2026-11-24T09:15:00-06:00" -> "09:15": the wall-clock time as the API wrote it.
export const hhmm = (iso: string) => iso.slice(11, 16);

// "2026-11-24T09:15:00-06:00" -> 555: minutes since midnight, as the solver counts.
export const minutesOf = (iso: string) => Number(iso.slice(11, 13)) * 60 + Number(iso.slice(14, 16));

// The same date and offset as `iso`, at `minutes` past midnight.
export function atMinutes(iso: string, minutes: number): string {
  const h = String(Math.floor(minutes / 60)).padStart(2, "0");
  const m = String(minutes % 60).padStart(2, "0");
  return `${iso.slice(0, 11)}${h}:${m}:00${iso.slice(19)}`;
}
