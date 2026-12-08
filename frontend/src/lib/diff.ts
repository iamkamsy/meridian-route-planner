import type { Plan } from "../api";

// Where each order sits in a plan: driver, run and position.
function placements(plan: Plan): Map<string, string> {
  const where = new Map<string, string>();
  for (const run of plan.runs)
    run.stops.forEach((s, k) => where.set(s.order_id, `${run.driver_id}/${run.run_no}/${k}`));
  return where;
}

// Orders that changed driver, run or position between two plans, or are new.
export function movedOrders(before: Plan, after: Plan): Set<string> {
  const old = placements(before);
  const moved = new Set<string>();
  for (const [id, place] of placements(after)) if (old.get(id) !== place) moved.add(id);
  return moved;
}
