// mongosh side of scripts/setup.py: the names and types of the connections in the Stream Processing workspace's
// connection registry. Prints one `RESULT <json>` line. Read-only; connections are created in the Atlas UI.
const r = sp.listConnections();
const list = Array.isArray(r) ? r : (r.connections ?? []);
print(`RESULT ${JSON.stringify(list.map((c) => ({ name: c.name, type: c.type })))}`);
