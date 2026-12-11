// The Studio's writes: every one is a POST to /api/desk/*, which the console forwards to the desk over
// HTTP (services/dashboard/desk.py). The console itself writes nothing. Returns the desk's answer, or a plain
// sentence when it couldn't be reached.
export async function sendDesk(path, body = {}) {
  try {
    const r = await fetch(`/api/desk/${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!r.ok) return { ok: false, reason: `The desk could not be asked: HTTP ${r.status}.` };
    return await r.json();
  } catch (e) {
    return { ok: false, reason: `The desk could not be asked: ${e.message || e}.` };
  }
}

export const STEPS = ["product", "sources", "contract", "policy", "offer", "release"];

export function nextStep(step) {
  const i = STEPS.indexOf(step);
  return i >= 0 && i < STEPS.length - 1 ? STEPS[i + 1] : null;
}

export function prevStep(step) {
  const i = STEPS.indexOf(step);
  return i > 0 ? STEPS[i - 1] : null;
}
