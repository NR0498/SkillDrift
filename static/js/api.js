export const LOCAL_API_BASE = "http://localhost:8000";

export function resolveApiBase() {
  if (window.SKILLDRIFT_API_BASE !== undefined) return window.SKILLDRIFT_API_BASE;
  const isLocal = ["localhost", "127.0.0.1", "::1"].includes(location.hostname);
  // Use same-origin relative URLs whenever served from the API host (including port 8000 and Vercel).
  // Fall back to LOCAL_API_BASE only when using a separate local frontend dev server port.
  if (isLocal && location.port && location.port !== "8000") {
    return LOCAL_API_BASE;
  }
  return "";
}

export async function requestJson(apiBase, path) {
  const url = apiBase ? `${apiBase}${path}` : path;
  const response = await fetch(url, {
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      if (body?.detail) {
        message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      }
    } catch {
      // Keep fallback message.
    }
    throw new Error(message);
  }
  return response.json();
}
