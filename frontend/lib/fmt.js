// Formatting shared by the pages, ported from services/dashboard/fmt.py (same thresholds, same units).

export function age(ms) {
  if (ms === null || ms === undefined) return "—";
  const s = ms / 1000;
  if (s < 1) return `${ms.toFixed(0)} ms`;
  if (s < 60) return `${s.toFixed(1)} s`;
  if (s < 3600) return `${(s / 60).toFixed(0)} min`;
  if (s < 86400) return `${(s / 3600).toFixed(1)} h`;
  return `${(s / 86400).toFixed(1)} d`;
}

export function plural(n, word) {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

export const DEP_LABEL = { current: "current", stopped: "paused", behind: "catching up", not_deployed: "not yet connected", unknown: "unknown",
  request_time: "asked at the answer" };

// Milliseconds as diagnostics prints them: whole, grouped, "—" when absent.
export function ms(v) {
  return v === null || v === undefined ? "—" : Math.round(v).toLocaleString("en-US");
}
