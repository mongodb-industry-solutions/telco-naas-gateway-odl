// The request body as tinted lines (keys, strings, numbers), headers listed above it: the Request panel of a call
// (the landing page's "Watch it work").
export function requestLines(req) {
  const lines = [{ indent: 0, kind: "standard", segments: [{ t: "{", c: "punct" }] }];
  const entries = Object.entries(req.body);
  entries.forEach(([k, v], i) => {
    const c = typeof v === "number" ? "num" : "str";
    lines.push({ indent: 1, kind: "standard", segments: [{ t: JSON.stringify(k), c: "key" }, { t: ": ", c: "punct" },
      { t: JSON.stringify(v), c }, ...(i < entries.length - 1 ? [{ t: ",", c: "punct" }] : [])] });
  });
  lines.push({ indent: 0, kind: "standard", segments: [{ t: "}", c: "punct" }] });
  const headers = Object.entries(req.headers).map(([k, v]) => ({ indent: 0, kind: "standard", segments: [{ t: `${k}: `, c: "key" }, { t: v, c: "str" }] }));
  return { lines: [...headers, { indent: 0, kind: "standard", segments: [{ t: "", c: "punct" }] }, ...lines] };
}
