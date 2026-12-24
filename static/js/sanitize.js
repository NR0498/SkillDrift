export function esc(value = "") {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;",
  }[char]));
}

export function safeHttpUrl(raw) {
  if (typeof raw !== "string" || !raw.trim()) return null;
  try {
    const parsed = new URL(raw.trim());
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      return parsed.href;
    }
  } catch {
    return null;
  }
  return null;
}

export function validateApiBase(raw) {
  const trimmed = String(raw || "").trim().replace(/\/+$/, "");
  if (!trimmed) return { valid: true, value: "" };
  try {
    const parsed = new URL(trimmed);
    const isLocalHost = ["localhost", "127.0.0.1", "::1"].includes(parsed.hostname);
    if (parsed.protocol === "https:" || (parsed.protocol === "http:" && isLocalHost)) {
      return { valid: true, value: `${parsed.origin}${parsed.pathname}`.replace(/\/+$/, "") };
    }
    return {
      valid: false,
      error: "Use an https:// URL (or http://localhost for local development).",
    };
  } catch {
    return { valid: false, error: "Enter a valid URL such as https://api.example.com." };
  }
}

export function formatCount(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "--";
  return Number(value).toLocaleString();
}

export function formatPct(value) {
  return `${Number(value).toFixed(2)}%`;
}

export function formatDrift(value) {
  const n = Number(value);
  const sign = n > 0 ? "+" : "";
  return `${sign}${n.toFixed(2)} pp`;
}

export function formatSlope(value) {
  const n = Number(value || 0);
  const sign = n > 0 ? "+" : "";
  return `${sign}${n.toFixed(3)} pp/day`;
}

export function statusTone(status) {
  if (status === "rising") return "var(--positive)";
  if (status === "declining") return "var(--negative)";
  return "var(--warning)";
}

export function statusText(status) {
  if (status === "rising") return "appearing more often";
  if (status === "declining") return "appearing less often";
  return "roughly unchanged";
}

export function shortText(value, limit = 180) {
  const clean = String(value || "").replace(/\s+/g, " ").trim();
  if (clean.length <= limit) return clean;
  return `${clean.slice(0, limit - 1)}…`;
}

const ACRONYMS = new Set([
  "sql", "aws", "gcp", "css", "html", "php", "api", "ai", "ml", "llm", "ios", "nlp", "etl", "ci/cd",
]);

export function isAcronym(value = "") {
  return ACRONYMS.has(String(value).trim().toLowerCase());
}

export function plural(count, one, many = `${one}s`) {
  return Number(count) === 1 ? one : many;
}

export function capitalize(value = "") {
  if (isAcronym(value)) return String(value).toUpperCase();
  const text = String(value);
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : "";
}
