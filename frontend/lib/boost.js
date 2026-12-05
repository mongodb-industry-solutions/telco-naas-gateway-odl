// What a Quality on Demand boost says about its length, in the words the audience reads, from the response as returned
// (CAMARA SessionInfo: `duration` in seconds, the duration the layer granted, and `expiresAt`). Nothing is invented: a
// response that is not an available session (a refusal, a 503) has no line.
import { hhmm } from "@/lib/feeds";
import { plural } from "@/lib/fmt";

export function boostSummary(response) {
  if (!response || response.qosStatus !== "AVAILABLE" || !Number.isFinite(response.duration) || response.duration <= 0) return null;
  const s = response.duration;
  const length = s % 3600 === 0 ? plural(s / 3600, "hour") : s % 60 === 0 ? plural(s / 60, "minute") : plural(s, "second");
  return `Boosted for ${length}${response.expiresAt ? `, until ${hhmm(response.expiresAt)}` : ""}.`;
}
