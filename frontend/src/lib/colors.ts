// Eight driver colors, distinct on the light basemap, in a fixed order (driver 1 = first).
const PALETTE = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"];

export function driverColor(driverIds: string[], id: string): string {
  return PALETTE[driverIds.indexOf(id) % PALETTE.length];
}
