// mongosh side of ingest/deploy.py. Never run by hand: deploy.py renders the pipeline and decides.
// Env: INGEST_ACTION = status | create | recreate | start | stop; INGEST_PROCESSOR; INGEST_PIPELINE
// (rendered JSON); INGEST_DLQ (JSON {connectionName, db, coll}). Prints one `RESULT <json>` line.
// INGEST_ACTION = status-all with INGEST_PROCESSORS (JSON list of names) describes several in one call.

const action = process.env.INGEST_ACTION;
const name = process.env.INGEST_PROCESSOR;

const find = (n) => sp.listStreamProcessors().find((p) => p.name === n);

function statsOf(n) {
  const r = sp[n].stats({ verbose: true });
  const s = r.stats ?? r;
  const pick = ["inputMessageCount", "outputMessageCount", "dlqMessageCount", "kafkaTotalOffsetLag", "lastCheckpoint", "lastMessageIn"];
  return JSON.parse(EJSON.stringify(Object.fromEntries(pick.map((k) => [k, s[k]])), { relaxed: true }));
}

function describe(n) {
  const p = find(n);
  if (!p) return { exists: false };
  const out = { exists: true, state: p.state ?? null, list_keys: Object.keys(p) };
  try { out.stats = statsOf(n); } catch (err) { out.stats_error = err.message; }
  return out;
}

function create() {
  const pipeline = JSON.parse(process.env.INGEST_PIPELINE);
  sp.createStreamProcessor(name, pipeline, { dlq: JSON.parse(process.env.INGEST_DLQ) });
  sp[name].start();
}

if (action === "status-all") {
  const names = JSON.parse(process.env.INGEST_PROCESSORS);
  print(`RESULT ${JSON.stringify(Object.fromEntries(names.map((n) => [n, describe(n)])))}`);
  quit();
}
if (action === "create") {
  create();
} else if (action === "recreate") {
  if (find(name)) sp[name].drop();
  create();
} else if (action === "start") {
  sp[name].start();
} else if (action === "stop") {
  sp[name].stop();
} else if (action !== "status") {
  throw new Error(`unknown INGEST_ACTION ${action}`);
}
print(`RESULT ${JSON.stringify(describe(name))}`);
