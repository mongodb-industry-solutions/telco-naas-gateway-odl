// Server-side reads from the FastAPI backend (server components only; the browser goes through Next's rewrites).
// Read-only by construction: every route called here is a GET on /api/*.
export const BACKEND_URL = process.env.BACKEND_URL || "http://localhost:8000";

export async function backend(path) {
  const response = await fetch(`${BACKEND_URL}${path}`, { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`backend ${path}: HTTP ${response.status}`);
  }
  return response.json();
}

// The same read, but a failure becomes null (the shell still renders and says what is unavailable).
export async function backendOrNull(path) {
  try {
    return await backend(path);
  } catch {
    return null;
  }
}
