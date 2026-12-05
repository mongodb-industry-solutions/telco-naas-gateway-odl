/** @type {import('next').NextConfig} */

import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

// The browser talks only to Next.js (same origin, no CORS). Next forwards the backend's routes to the FastAPI
// app at BACKEND_URL: http://localhost:8000 locally and in a multi-container pod (backend sidecar).
// `/api` alone stays Next's own health route (app/api/route.js); `/api/<anything>` is the backend's.
const BACKEND_URL = process.env.BACKEND_URL || "http://localhost:8000";

const nextConfig = {
  // the live check builds its own copy beside `make dashboard`'s (NEXT_DIST_DIR=.next-check).
  distDir: process.env.NEXT_DIST_DIR || ".next",
  // The repo root has its own package-lock.json (ajv schema tooling), so Next would infer the repo as the
  // workspace and watch all of it (Python caches, docs, review images), reloading the page on every write.
  turbopack: { root: dirname(fileURLToPath(import.meta.url)) }, // no trailing separator
  // next dev serves its client chunks and HMR to localhost only; allow 127.0.0.1 too (scripts and tests use it).
  allowedDevOrigins: ["127.0.0.1"],
  // No dev-mode badge in the corner: review screenshots show the console as a viewer sees it.
  devIndicators: false,
  // Next 16 writes every request to .next/dev/logs/next-development.log; on Windows the dev watcher picked that
  // write up as a change, recompiled and fully reloaded the page, which requested the page again: a reload loop
  // from a cold start. With development logging off there is no write and no loop. The cost is the
  // per-request lines in the terminal, which nothing here uses.
  logging: false,
  // The rewrite proxy cuts a request at 30 s by default (Next 16.4: experimental.proxyTimeout, in ms, read in
  // dist/server/lib/router-server.js). The ledger assistant can take longer (it answered in 32.8 s once, and
  // services/dashboard/assistant.py allows TIMEOUT_S = 150), so the proxy waits longer than the assistant does.
  // a test holds this value above TIMEOUT_S.
  experimental: { proxyTimeout: 170_000 },
  async rewrites() {
    return [
      { source: "/api/:path+", destination: `${BACKEND_URL}/api/:path+` },
      { source: "/events", destination: `${BACKEND_URL}/events` },
    ];
  },
};

export default nextConfig;
