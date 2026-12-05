// The Product call (also the Studio's Sandbox test): POST /api/product-call, which the console forwards to the answer
// service over HTTP (services/dashboard/product_call.py); the answer service writes the receipt, never the console.
export async function callProduct(params) {
  try {
    const r = await fetch(`/api/product-call?${new URLSearchParams(params)}`, { method: "POST" });
    return r.ok ? await r.json() : { ok: false, reason: `The call could not be made: HTTP ${r.status}.` };
  } catch (e) {
    return { ok: false, reason: `The call could not be made: ${e.message || e}.` };
  }
}
